"""OpenAI request contract and safe failures; no fabricated success responses."""
import json
from types import SimpleNamespace
import httpx
import pytest
from openai import RateLimitError
from scout import graph
from scout.config import ModelError
from scout.schema import Request


def test_openai_request_auth_schema_and_failure(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-secret")
    model = graph.language_model()
    calls = []
    def reject(request):
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-only-secret"
        payload = json.loads(request.content)
        assert payload["model"] == "gpt-4.1-mini"
        assert payload["response_format"]["type"] == "json_schema"
        calls.append(True)
        raise httpx.ConnectError("test-only-secret", request=request)
    model.root_client.close()
    with httpx.Client(transport=httpx.MockTransport(reject)) as client:
        model.root_client._client = client
        with pytest.raises(ModelError) as caught:
            graph.advise(model, Request(role="Software Engineer", location="London", mode="live"))
    assert calls and "unreachable" in str(caught.value)
    assert "test-only-secret" not in str(caught.value)


@pytest.mark.parametrize("stage", ["planning", "selection", "analysis"])
def test_quota_failure_stops_each_stage_without_retry(stage):
    calls = []
    def fail(*args):
        calls.append(True)
        raise RateLimitError("private-body", response=httpx.Response(429, request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions")), body={"code": "insufficient_quota"})
    model = SimpleNamespace(
        with_structured_output=lambda *a, **k: SimpleNamespace(invoke=fail),
        bind_tools=lambda *a, **k: SimpleNamespace(invoke=fail),
    )
    req = Request(role="Software Engineer", location="London", mode="live")
    with pytest.raises(ModelError, match="insufficient_quota"):
        if stage == "planning":
            graph.advise(model, req)
        elif stage == "selection":
            graph.choose_titles(model, SimpleNamespace(name="search_jobs"), [req.role], {"request": req, "searches": []}, 30)
        else:
            graph.read_batch(model, [], req)
    assert len(calls) == 1
