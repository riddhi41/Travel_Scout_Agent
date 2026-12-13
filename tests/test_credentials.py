"""Credential failures, explicit live errors, and secret-safe diagnostics."""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from scout import graph, jobs
from scout.config import ConfigurationError, ModelError
from scout.schema import Request


@pytest.mark.parametrize("value", [None, "", "  ", "your_model_here"])
def test_missing_model_is_explicit(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("OPENAI_API_KEY", value)
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        graph.language_model()


@pytest.mark.parametrize("present", [None, "ADZUNA_APP_ID", "ADZUNA_APP_KEY"])
def test_missing_adzuna_never_requests_or_uses_snapshot(monkeypatch, present):
    if present:
        monkeypatch.setenv(present, "test-only-credential")
    def unexpected(*args, **kwargs):
        pytest.fail("Missing credentials must not fetch data or use a snapshot")
    monkeypatch.setattr(jobs, "download", unexpected)
    monkeypatch.setattr(jobs, "snapshot", unexpected)
    rows, issues = jobs.adzuna("Engineer", "London", 30, "gb")
    assert rows == [] and "Missing credentials" in issues[0]
    assert "test-only-credential" not in issues[0]
    assert jobs.provider("live") == ("Adzuna" if present else "Ashby live")


def test_live_without_model_cannot_produce_keyword_brief():
    req = Request(role="Engineer", location="London", mode="live")
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        graph.build_graph().invoke({"original": req}, {"configurable": {"thread_id": "missing"}})


def test_config_reports_missing_model():
    from app import config
    data = config()
    assert data["model"] is False and data["live"] == "Ashby live"
    assert any("OPENAI_API_KEY" in issue for issue in data["issues"])


def test_model_failures_reach_both_http_interfaces(monkeypatch):
    import app
    message = "OpenAI quota is exhausted (HTTP 429)."
    def fail(*args, **kwargs):
        raise ModelError(message)
    monkeypatch.setattr(app.graph, "invoke", fail)
    monkeypatch.setattr(app.graph, "stream", fail)
    client = TestClient(app.app)
    payload = {"role": "Software Engineer", "location": "London", "mode": "live"}
    response = client.post("/api/runs", json=payload)
    assert response.status_code == 503 and response.json()["detail"] == message
    streamed = client.post("/api/stream/runs", json=payload)
    events = [json.loads(line) for line in streamed.text.splitlines()]
    assert events == [{"type": "error", "message": message}]


@pytest.mark.parametrize("logger_name", ["httpx", "openai._base_client"])
def test_client_diagnostics_do_not_log_secrets(caplog, logger_name):
    with caplog.at_level(logging.DEBUG, logger=logger_name):
        logging.getLogger(logger_name).info("URL includes app_key=test-only-private-value")
        logging.getLogger(logger_name).warning("Response includes test-only-private-value")
    assert "test-only-private-value" not in caplog.text
