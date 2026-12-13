"""Regression scenarios for the assessment, using explicitly synthetic fixtures."""

from types import SimpleNamespace

import pytest
from langgraph.types import Command
from test_scout import client, job
from model_fixtures import FixtureModel

import app
from scout import graph, jobs
from scout.report import markdown
from scout.schema import Brief, Posting, Request


def invoke(req, model=None):
    if req.mode == "live" and model is None:
        model = FixtureModel()
    g = graph.build_graph(model)
    config = {"configurable": {"thread_id": "requirements"}, "recursion_limit": 100}
    return g, config, g.invoke({"original": req}, config)


def test_clear_bangalore_and_explicit_nodes():
    g, _, state = invoke(Request(role="Data Analyst", location="Bangalore"))
    assert "__interrupt__" not in state
    assert state["answers"] == []
    assert {
        "intake",
        "assess",
        "clarify",
        "plan_search",
        "fetch",
        "deduplicate",
        "evaluate",
        "analyse",
        "write",
    } <= set(g.nodes)
    assert state["retry_count"] == 2
    assert state["brief"].run_notes.retries == 2
    assert len({(tuple(s["titles"]), s["days"]) for s in state["searches"]}) == 3


def test_same_checkpoint_and_all_preferences_survive():
    original = Request(
        role="Engineer",
        location="Texas",
        seniority="Senior",
        workplace="Remote",
        currency="CAD",
        review=True,
    )
    g, c, first = invoke(original)
    assert set(first["__interrupt__"][0].value["questions"]) == {"role", "location"}
    snapshot = g.get_state(c)
    assert snapshot.values["original"] == original
    assert snapshot.next == ("clarify",)
    second = g.invoke(Command(resume={"role": "Software Engineer", "location": "whole state"}), c)
    assert second["original"] == original
    assert len(second["answers"]) == 2
    assert second["__interrupt__"][0].value["kind"] == "review"
    plan = second["plan"]
    assert (plan.location, plan.seniority, plan.workplace, plan.currency) == (
        "Texas",
        "Senior",
        "Remote",
        "CAD",
    )
    # Date cap leaves no new parameters. Do not issue identical requests.
    final = g.invoke(Command(resume=plan.model_dump() | {"days": 365, "titles": ["Software Engineer"]}), c)
    assert len(final["searches"]) == 1
    assert final["brief"].run_notes.retries == 0


def test_unknown_dates_urls_and_invalid_pay(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    monkeypatch.setattr(jobs, "BOARDS", ["Fixture"])
    row = Posting(
        title="Data Analyst",
        employer="Fixture",
        location="Bangalore",
        source="Ashby",
        source_id="fixture-1",
        low="nan",
        high="not available",
        published="bad date",
    )
    monkeypatch.setattr(jobs, "ashby", lambda _: ([row], []))
    _, _, state = invoke(Request(role="Data Analyst", location="Bangalore", mode="live", currency="INR"))
    brief = state["brief"]
    assert brief.pay.median is None and brief.pay.disclosed == 0
    assert brief.posted_last_7_days == 0
    assert brief.run_notes.analysed == brief.run_notes.unique == 1
    assert brief.run_notes.retrieved == 3
    assert brief.evidence[0].source_id == "fixture-1"
    assert "no usable published date" in markdown(brief)
    assert "(None)" not in markdown(brief)
    assert Brief.model_validate_json(brief.model_dump_json()) == brief
    assert len(brief.insights[0].evidence) == 1


@pytest.mark.parametrize("payload", [None, [], {"jobs": None}, {"jobs": [None, {}, 42]}])
def test_malformed_api_payload(payload):
    rows, issues = jobs.ashby("Fixture", payload if payload is not None else [])
    assert rows == [] and issues


def test_source_ids_and_query_identifiers():
    first = job(source="A", source_id="123")
    copied = job(2, source="A", source_id="123", title="Changed title")
    assert len(jobs.dedupe([first, copied])) == 1
    rows = [
        job(1, url="https://example.org/job?id=1", title="Engineer 1"),
        job(2, url="https://example.org/job?id=2", title="Engineer 2"),
    ]
    assert len(jobs.dedupe(rows)) == 2


def test_tool_auto_choice_and_invalid_output(monkeypatch):
    attempts = []

    class Broken:
        def bind_tools(self, tools, **kwargs):
            assert kwargs["tool_choice"] == "auto"
            attempts.append(1)
            return SimpleNamespace(
                invoke=lambda _: SimpleNamespace(
                    tool_calls=[{"name": "search_jobs", "args": {"titles": ["Unapproved title"]}}]
                )
            )

    req = Request(role="Software Engineer", location="New York")
    with pytest.raises(graph.ModelError, match="Tool selection failed"):
        graph.choose_titles(
            Broken(), SimpleNamespace(name="search_jobs"), ["Software Engineer"],
            {"request": req, "searches": []}, 30,
        )
    assert len(attempts) == 2

    class Malformed:
        def with_structured_output(self, *args, **kwargs):
            return SimpleNamespace(invoke=lambda _: {"readings": [{"index": 999}]})

    with pytest.raises(graph.ModelError, match="Posting analysis failed"):
        graph.read_batch(Malformed(), [job()], req)


def test_api_exception_returns_partial_brief(monkeypatch):
    class FailingTool:
        name = "search_jobs"

        def invoke(self, args):
            raise RuntimeError("private upstream failure")

    monkeypatch.setattr(graph, "job_tool", lambda *args: FailingTool())
    _, _, state = invoke(Request(role="Data Analyst", location="Bangalore"))
    brief = state["brief"]
    assert not brief.evidence and brief.pay.median is None
    assert len(state["searches"]) == 3
    assert all(i.confidence == "Low" for i in brief.insights)
    assert "private upstream" not in brief.model_dump_json()


def test_pause_recovery_endpoint():
    first = client.post("/api/runs", json={"role": "Engineer", "location": "Texas"}).json()
    path = f"/api/runs/{first['thread']}/{first['token']}"
    assert client.get(path).json() == first
    reply = client.post(path, json={"role": "Data Analyst", "location": "Bangalore"}).json()
    assert reply["brief"]["run_notes"]["original"]["role"] == "Engineer"
    assert client.get(path).status_code == 409


def test_transient_execution_failure_can_retry_resume(monkeypatch):
    first = client.post("/api/runs", json={"role": "Engineer", "location": "Texas"}).json()
    path = f"/api/runs/{first['thread']}/{first['token']}"
    real = app.graph.invoke

    def fail(*args, **kwargs):
        raise RuntimeError("private")

    monkeypatch.setattr(app.graph, "invoke", fail)
    answer = {"role": "Data Analyst", "location": "Bangalore"}
    assert client.post(path, json=answer).status_code == 503
    assert client.get(path).status_code == 200
    monkeypatch.setattr(app.graph, "invoke", real)
    assert client.post(path, json=answer).status_code == 200


def test_aggregate_pay_currency_periods_and_skill_counts(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    monkeypatch.setattr(jobs, "BOARDS", ["Fixture"])
    rows = [
        job(1, low=10000, high=10000, currency="USD", period="1 YEAR"),
        job(2, low=20000 / 12, high=20000 / 12, currency="USD", period="1 MONTH"),
        job(3, low=30000 / 2080, high=30000 / 2080, currency="USD", period="1 HOUR"),
        job(4, low=40000, high=40000, currency="USD", period="1 YEAR"),
        job(5, low=999999, high=999999, currency="EUR", period="1 YEAR"),
        job(6),
    ]
    monkeypatch.setattr(jobs, "ashby", lambda _: (rows, []))
    _, _, state = invoke(Request(role="Software Engineer", location="New York", mode="live"))
    b = state["brief"]
    assert (b.pay.p25, b.pay.median, b.pay.p75) == (17500, 25000, 32500)
    assert (b.pay.disclosed, b.pay.comparable, b.pay.disclosure_pct) == (5, 4, 83.3)
    assert b.skills == {"PostgreSQL": 6, "SQL": 6}
    assert b.run_notes.unique == 6 and b.run_notes.retrieved == 18
    assert all(len(i.evidence) == i.postings for i in b.insights)
