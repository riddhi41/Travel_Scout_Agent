"""Geographic relevance, arbitrary inputs, preferences and real graph status."""

import json
from datetime import date

import pytest
from langgraph.types import Command
from test_scout import client
from model_fixtures import FixtureModel

from scout import jobs
from scout.filters import seniority, workplace
from scout.geography import location_matches, resolve
from scout.graph import build_graph
from scout.schema import Posting, Request

CASES = [
    ("Data Analyst", "Bangalore", "IN", "Bengaluru, Karnataka, India", "INR"),
    ("Product Manager", "Mumbai", "IN", "Mumbai, Maharashtra, India", "INR"),
    ("Software Engineer", "London", "GB", "London, England, United Kingdom", "GBP"),
    ("Civil Engineer", "Texas", "US", "Austin, Texas, United States", "USD"),
    ("Marketing Manager", "New York", "US", "New York City, New York, United States", "USD"),
    ("Business Analyst", "Pune", "IN", "Pune, Maharashtra, India", "INR"),
    ("Data Scientist", "Singapore", "SG", "Singapore", "SGD"),
    ("UX Designer", "Toronto", "CA", "Toronto, Ontario, Canada", "CAD"),
]


def fixture(role, location, **changes):
    return Posting(
        **(
            {
                "title": role,
                "location": location,
                "source": "Test fixture",
                "employer": "Fixture employer",
                "published": date.today().isoformat(),
                "workplace": "Remote",
                "description": "SQL and Python required. 5 years of experience.",
                "low": 100000,
                "high": 120000,
                "currency": "USD",
                "period": "1 YEAR",
            }
            | changes
        )
    )


@pytest.mark.parametrize("role,query,country,posting_location,currency", CASES)
def test_all_requested_combinations(monkeypatch, role, query, country, posting_location, currency):
    monkeypatch.setenv("ADZUNA_APP_ID", "test")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test")
    calls = []

    def search(title, where, days, code):
        calls.append((title, where, code))
        return [
            fixture(role, posting_location, currency=currency),
            fixture(
                role,
                "London, Ontario, Canada" if country != "CA" else "London, UK",
                employer="Wrong country",
            ),
        ], []

    monkeypatch.setattr(jobs, "adzuna", search)
    req = Request(
        role=role, location=query, mode="live", currency=currency, seniority="Senior", workplace="Remote"
    )
    g = build_graph(FixtureModel())
    config = {"configurable": {"thread_id": "dynamic"}, "recursion_limit": 100}
    result = g.invoke({"original": req}, config)
    if query == "Texas":
        assert "location" in result["__interrupt__"][0].value["questions"]
        result = g.invoke(Command(resume={"location": "whole state"}), config)
    assert "__interrupt__" not in result
    assert result["original"] == req
    assert result["plan"].location == query
    assert result["plan"].resolved_location.country_code == country
    assert result["plan"].seniority == "Senior" and result["plan"].workplace == "Remote"
    assert result["brief"].location == query
    assert len(result["brief"].evidence) == 1
    assert result["brief"].pay.currency == currency
    assert all(t == role and c == country for t, w, c in calls)
    assert len(calls) == 3


def test_adzuna_country_parameters(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "test")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test")
    monkeypatch.setenv("ADZUNA_COUNTRY", "us")  # Must not override the actual hiring location.
    requests = []
    monkeypatch.setattr(jobs, "download", lambda url, **p: requests.append((url, p)) or {"results": []})
    for query, expected in [("Bangalore", "in"), ("London", "gb"), ("Toronto", "ca"), ("Sydney", "au")]:
        jobs.adzuna("Arbitrary Job Role", query, 30)
        url, parameters = requests[-1]
        assert f"/{expected}/search/1" in url
        assert parameters["where"] == query and parameters["distance"] == 1
        assert parameters["content-type"] == "application/json"


@pytest.mark.parametrize(
    "query,text,expected",
    [
        ("Bangalore", "Bengaluru, India", True),
        ("San Francisco California USA", "San Francisco, CA", True),
        ("London", "London, Ontario, Canada", False),
        ("London, Canada", "London, Ontario, Canada", True),
        ("London", "London, Ontario", False),
        ("San Francisco", "San Francisco, CA", True),
        ("London", "London, CA", False),
        ("Texas", "Austin, TX, USA", True),
        ("Texas", "San Francisco, California, USA", False),
        ("New York", "New York City, USA", True),
        ("Toronto", "Vancouver, Canada", False),
        ("India", "Mumbai, India", True),
        ("Remote India", "Remote (India)", True),
        ("Remote India", "Remote - India", True),
        ("Remote worldwide", "Remote (US)", False),
        ("Remote worldwide", "Remote worldwide", True),
        ("Europe", "London, United Kingdom", True),
    ],
)
def test_geographic_relevance(query, text, expected):
    place, question = resolve(query)
    assert question is None
    assert location_matches(place, text, "Remote") == expected


def test_ambiguity_and_unseen_input(monkeypatch):
    assert resolve("Springfield")[1]
    assert resolve("Georgia")[1]
    place, question = resolve("Uncatalogued Settlement")
    assert question and place.kind == "unknown"
    # No role allow-list. New titles go all the way through the graph.
    monkeypatch.setattr(jobs, "snapshot", lambda: {"date": date.today().isoformat(), "jobs": []})
    req = Request(role="Quantum Materials Reliability Specialist", location="Berlin")
    result = build_graph(FixtureModel()).invoke(
        {"original": req}, {"configurable": {"thread_id": "unseen"}, "recursion_limit": 100}
    )
    assert result["plan"].titles == [req.role]
    assert result["brief"].run_notes.analysed == 0


def test_smaller_places_and_named_metropolitan_areas_require_country_evidence():
    for query in ["Uncatalogued Settlement, UK", "San Francisco Bay Area, USA"]:
        place, question = resolve(query)
        assert question is None and place.kind == "locality"
        assert place.source == "User-supplied locality and country"
        assert location_matches(place, query)
        assert not location_matches(
            place, "San Francisco, USA" if place.country_code == "US" else "London, UK"
        )
    assert resolve("Uncatalogued Settlement")[1]


@pytest.mark.parametrize(
    "title,description,expected",
    [
        ("Analyst", "Requires 6 years of relevant experience.", "Senior"),
        ("Junior Analyst", "Work with senior analysts.", "Junior"),
        ("Analyst", "No experience requirements specified.", "Unknown"),
        ("Director of Marketing", "Collaborate with executives.", "Director"),
        ("Chief Financial Officer", "", "Executive"),
        ("Analyst", "2 years of experience.", "Mid"),
    ],
)
def test_seniority_from_role_and_description(title, description, expected):
    assert seniority(fixture(title, "London", description=description)) == expected


@pytest.mark.parametrize(
    "description,expected",
    [
        ("This is a fully remote position.", "Remote"),
        ("Hybrid with 2 days in the office.", "Hybrid"),
        ("Remote work is not available.", "On-site"),
        ("Work with remote teams.", "Unknown"),
    ],
)
def test_workplace(description, expected):
    assert workplace(fixture("Analyst", "London", workplace="", description=description)) == expected


def test_streamed_status_and_no_fetch_before_approval():
    first = client.post("/api/stream/runs", json={"role": "Engineer", "location": "Texas", "review": True})
    events = [json.loads(line) for line in first.text.splitlines()]
    nodes = [e["node"] for e in events if e["type"] == "progress"]
    assert nodes == ["intake", "assess", "clarify"]
    pause = events[-1]["data"]
    url = f"/api/stream/runs/{pause['thread']}/{pause['token']}"
    reply = client.post(url, json={"role": "Data Analyst", "location": "Bangalore"})
    events = [json.loads(line) for line in reply.text.splitlines()]
    assert "fetch" not in [e.get("node") for e in events]
    pause = events[-1]["data"]
    assert pause["pause"]["kind"] == "review"
    url = f"/api/stream/runs/{pause['thread']}/{pause['token']}"
    reply = client.post(url, json=pause["pause"]["plan"])
    events = [json.loads(line) for line in reply.text.splitlines()]
    assert "fetch" in [e.get("node") for e in events]
    assert events[-1]["type"] == "result"
    assert events[-1]["data"]["brief"]["run_notes"]["original"]["role"] == "Engineer"


def test_samples_are_read_only(monkeypatch):
    monkeypatch.setattr(jobs, "download", lambda *a, **k: pytest.fail("A sample must not fetch jobs"))
    response = client.get("/api/examples/clear")
    assert response.status_code == 200 and response.json()["report_type"] == "sample"


def test_separate_salary_currencies(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    monkeypatch.setattr(jobs, "BOARDS", ["Fixture"])
    rows = [
        fixture("UX Designer", "Toronto, Canada", currency="CAD", source_id="1"),
        fixture("UX Designer 2", "Toronto, Canada", currency="USD", low=200000, high=240000, source_id="2"),
    ]
    monkeypatch.setattr(jobs, "ashby", lambda _: (rows, []))
    req = Request(role="UX Designer", location="Toronto", currency="CAD", mode="live")
    result = build_graph(FixtureModel()).invoke(
        {"original": req}, {"configurable": {"thread_id": "currencies"}, "recursion_limit": 100}
    )
    b = result["brief"]
    assert b.pay.median == 110000
    assert b.pay_by_currency["USD"].median == 220000
    assert b.pay_by_currency["CAD"].median == 110000
    assert b.evidence[0].original_period == "1 YEAR"
