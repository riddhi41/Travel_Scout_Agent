import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import app
from scout import graph, jobs
from scout.report import confidence, evidence, markdown, percentile
from scout.schema import Brief, Posting, Request
from scout.skills import keywords

client = TestClient(app.app)
config = {"configurable": {"thread_id": "test"}, "max_concurrency": 3}


def job(i=0, **updates):
    row = {
        "url": f"https://example.org/post/{i}",
        "title": f"Software Engineer {i}",
        "employer": "North",
        "published": jobs.date.today().isoformat(),
        "location": "New York",
        "description": "SQL SQL Postgres PostgreSQL",
    }
    return Posting(**(row | updates))


def test_examples():
    for case in ["clear", "ambiguous"]:
        res = client.get("/api/examples/" + case).json()
        brief = Brief.model_validate(res["brief"])
        assert brief.run_notes.analysed == len(brief.evidence) > 0
        assert bool(brief.run_notes.questions) == (case == "ambiguous")
        assert res["markdown"] == markdown(brief)
        assert all(str(r.url) in res["markdown"] for r in brief.evidence)


def test_vague_reprompt_review_and_stale_token():
    def resume_path(r):
        return f"/api/runs/{r['thread']}/{r['token']}"

    r = client.post("/api/runs", json={"role": "Engineer", "location": "Texas", "review": True}).json()
    assert set(r["pause"]["questions"]) == {"role", "location"}
    path = resume_path(r)
    assert client.post(path, json={}).status_code == 422
    r2 = client.post(path, json={"role": "not sure", "location": "New York"}).json()
    assert r2["thread"] == r["thread"] and set(r2["pause"]["questions"]) == {"role"}
    assert client.post(path, json={"role": "Product Manager"}).status_code == 409
    r3 = client.post(resume_path(r2), json={"role": "Software Engineer"}).json()
    assert r3["pause"]["kind"] == "review"
    plan = r3["pause"]["plan"]
    assert client.post(resume_path(r3), json=plan | {"days": 900}).status_code == 422
    r4 = client.post(resume_path(r3), json=plan | {"target": 1, "days": 90}).json()
    log = r4["brief"]["run_notes"]
    assert log["analysed"] and len(log["searches"]) == 1
    assert len(log["questions"]) == 3 and log["searches"][0]["days"] == 90


def test_zero_and_retry_budget():
    result = client.post("/api/runs", json={"role": "Polar Historian", "location": "Leh"}).json()
    b = Brief.model_validate(result["brief"])
    assert not b.evidence and b.pay.median is None and b.pay.disclosure_pct is None
    assert [s["days"] for s in b.run_notes.searches] == [30, 60, 120]
    assert all(i.confidence == "Low" for i in b.insights)
    assert "Below the target" in result["markdown"]


def test_normalization():
    assert keywords("SQL SQL MySQL Postgres PostgreSQL") == ["MySQL", "PostgreSQL", "SQL"]
    assert len(jobs.dedupe([job(), job(1, title=job().title), job(title="Other")])) == 1
    assert jobs.in_location("Bangalore", "Bengaluru, Karnataka")
    assert not jobs.in_location("Yorkshire", "York, UK")
    assert percentile([1, 2, 3, 4, 5], 0.25) == 2
    assert confidence(30, 0.8, True) == "Medium"
    assert confidence(30, 0.8, False) == "High"


@pytest.mark.parametrize(
    "period,currency,lo,hi,expected",
    [
        ("1 HOUR", "USD", 20, 30, 52000),
        ("1 MONTH", "USD", 3000, 5000, 48000),
        ("1 YEAR", "USD", 100, 200, 150),
        ("1 YEAR", "CAD", 100, 200, None),
        ("1 DAY", "USD", 10, 20, None),
        ("1 YEAR", "USD", 100, None, None),
        ("1 YEAR", "USD", 200, 100, None),
    ],
)
def test_pay(period, currency, lo, hi, expected):
    row = job(period=period, currency=currency, low=lo, high=hi)
    assert evidence(row, [], "USD").annual_midpoint == expected


class ModelDouble:
    def __init__(self):
        self.calls = []
        self.sizes = []

    def bind_tools(self, tools, **kwargs):
        self.calls.append(tools[0].name)
        return SimpleNamespace(
            invoke=lambda _: SimpleNamespace(
                tool_calls=[{"name": "search_jobs", "args": {"titles": ["Software Engineer"]}}]
            )
        )

    def with_structured_output(self, schema, **kwargs):
        def invoke(messages):
            if schema is graph.SearchAdvice:
                return schema(role_question=None, location_question=None, alternate_titles=[])
            rows = json.loads(messages[1][1])["postings"]
            self.sizes.append(len(rows))
            return graph.Batch(
                readings=[
                    graph.Reading(
                        index=r["index"],
                        relevant=True,
                        comparable_base_pay=True,
                        skills=["Postgres", "PostgreSQL", "Hallucination"],
                    )
                    for r in rows
                ]
            )

        return SimpleNamespace(invoke=invoke)


def test_parallel_model_and_validated_evidence(monkeypatch):
    model = ModelDouble()
    monkeypatch.setattr(jobs, "provider", lambda mode: "Ashby live")
    monkeypatch.setattr(jobs, "BOARDS", ["A"])
    monkeypatch.setattr(jobs, "ashby", lambda board: ([job(i) for i in range(225)], []))
    req = Request(role="Software Engineer", location="New York", mode="live")
    b = graph.build_graph(model).invoke({"original": req}, config)["brief"]
    assert model.calls == ["search_jobs"]
    assert sum(model.sizes) == 225 and max(model.sizes) == graph.BATCH_SIZE
    assert b.skills == {"PostgreSQL": 225} and len(b.evidence) == 225


def test_failed_model_stops_without_keyword_fallback():
    req = Request(role="Software Engineer", location="New York", mode="live")
    with pytest.raises(graph.ModelError, match="Posting analysis failed"):
        graph.read_batch(object(), [job()], req)


@pytest.mark.parametrize("failure", ["rate_limit", "timeout", "server"])
def test_http_errors(monkeypatch, failure):
    attempts = []

    def fail(*args, **kwargs):
        attempts.append(1)
        if failure == "timeout":
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(
            429 if failure == "rate_limit" else 503, request=httpx.Request("GET", "https://example.org")
        )

    monkeypatch.setattr(jobs.httpx, "get", fail)
    monkeypatch.setattr(jobs.time, "sleep", lambda x: None)
    rows, warnings = jobs.ashby("test")
    assert len(attempts) == 2 and warnings and not rows


def test_invalid_and_predicted_pay(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "test")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test")
    monkeypatch.setenv("ADZUNA_COUNTRY", "us")
    data = {
        "redirect_url": "https://example.org/ad",
        "title": "Designer",
        "location": {"display_name": "Austin"},
        "created": "2026-11-02",
        "salary_is_predicted": 1,
        "salary_min": 90000,
        "salary_max": 140000,
    }
    monkeypatch.setattr(jobs, "download", lambda *a, **k: {"results": [{}, data]})
    rows, warnings = jobs.adzuna("Designer", "Austin", 30)
    assert warnings and len(rows) == 1 and rows[0].low is None
