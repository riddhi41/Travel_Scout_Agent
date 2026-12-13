"""Groq configuration and request failures, separate from real API verification."""
import json
import httpx
import pytest
from scout.config import ConfigurationError, ModelError, live_configuration_issues, model_failure, model_provider
from scout.graph import SearchAdvice, advise
from scout.llm import language_model
from scout.schema import Request
from openai import APIStatusError


@pytest.fixture(autouse=True)
def groq_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setattr("scout.llm._groq_rate_limiter", None)


def test_default_provider(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER")
    assert model_provider() == "groq"


def test_groq_uses_only_its_own_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only-groq-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-openai-secret")
    monkeypatch.setenv("OPENAI_MODEL", "wrong-model")
    model = language_model()
    assert model.model_name == "openai/gpt-oss-20b"
    assert model.openai_api_base == "https://api.groq.com/openai/v1"
    assert model.openai_api_key.get_secret_value() == "test-only-groq-secret"
    assert model.max_tokens == 2048
    assert model.metadata["provider"] == "groq"
    assert "test-only-groq-secret" not in repr(model)
    assert "test-only-openai-secret" not in repr(model)


def test_custom_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only-groq")
    monkeypatch.setenv("GROQ_MODEL", "custom-model")
    model = language_model()
    assert model.model_name == "custom-model" and model.reasoning_effort is None


@pytest.mark.parametrize("value", [None,"","  ","your_key_here"])
def test_missing_groq_never_uses_openai(monkeypatch, value):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-openai")
    if value is not None:
        monkeypatch.setenv("GROQ_API_KEY", value)
    with pytest.raises(ConfigurationError, match="GROQ_API_KEY"):
        language_model()
    assert any("GROQ_API_KEY" in issue for issue in live_configuration_issues())


def test_invalid_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "invalid-private-value")
    with pytest.raises(ConfigurationError, match="LLM_PROVIDER") as caught:
        language_model()
    assert "invalid-private-value" not in str(caught.value)


def test_groq_request_contract(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only-groq-secret")
    model = language_model()
    calls = []
    def reject(request):
        assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-only-groq-secret"
        payload=json.loads(request.content)
        assert payload["model"] == "openai/gpt-oss-20b"
        assert payload["response_format"]["json_schema"]["strict"] is True
        assert payload["reasoning_effort"] == "low"
        calls.append(True)
        raise httpx.ConnectError("test-only-groq-secret", request=request)
    model.root_client.close()
    model.root_client.max_retries=0
    with httpx.Client(transport=httpx.MockTransport(reject)) as client:
        model.root_client._client=client
        with pytest.raises(ModelError, match="Groq is unreachable") as caught:
            advise(model, Request(role="Software Engineer", location="London", mode="live"))
    assert calls and "test-only-groq-secret" not in str(caught.value)


@pytest.mark.parametrize("status,expected",[(401,"GROQ_API_KEY"),(403,"GROQ_API_KEY"),(404,"GROQ_MODEL"),(413,"token limit"),(429,"rate limit")])
def test_safe_groq_errors(status, expected):
    error=APIStatusError("test-only-private-body", response=httpx.Response(status,request=httpx.Request("POST","https://api.groq.com/openai/v1/chat/completions")),body={})
    message=model_failure(error)
    assert "Groq" in message and expected in message
    assert "test-only-private-body" not in message


def test_groq_streaming_completes_without_worker_deadlock():
    # A subprocess timeout bounds the test if a future worker change deadlocks.
    import os
    import subprocess
    import sys
    code = """
import json
from fastapi.testclient import TestClient
from app import app
response=TestClient(app).post('/api/stream/runs',json={'role':'Product Manager','location':'San Francisco','mode':'snapshot'})
events=[json.loads(line) for line in response.text.splitlines()]
assert any(e['type']=='progress' for e in events)
assert any(e['type']=='result' and 'brief' in e['data'] for e in events)
assert not any(e['type']=='error' for e in events)
"""
    env=dict(os.environ, LLM_PROVIDER="groq", PYTHON_DOTENV_DISABLED="1")
    result=subprocess.run([sys.executable,"-c",code],env=env,capture_output=True,text=True,timeout=20)
    assert result.returncode == 0, "Snapshot streaming failed under Groq worker settings"


@pytest.mark.parametrize("code,expected_calls",[("tool_use_failed",2),("json_validate_failed",2),("invalid_request_error",1)])
def test_output_failure_gets_bounded_retry_but_bad_request_does_not(code,expected_calls):
    from types import SimpleNamespace
    from openai import BadRequestError
    calls=[]
    def fail(*args):
        calls.append(True)
        raise BadRequestError("private-body",response=httpx.Response(400,request=httpx.Request("POST","https://api.groq.com/openai/v1/chat/completions")),body={"code":code})
    model=SimpleNamespace(with_structured_output=lambda *a, **k: SimpleNamespace(invoke=fail))
    with pytest.raises(ModelError) as caught:
        advise(model,Request(role="Software Engineer",location="London",mode="live"))
    assert len(calls)==expected_calls
    assert "private-body" not in str(caught.value)


def test_shared_groq_request_pacing():
    # Verify the production limiter's shared, non-bursting configuration.
    import subprocess, sys
    code="from scout.llm import _groq_rate_limiter as r; assert r.requests_per_second == 1/15; assert r.max_bucket_size == 1"
    assert subprocess.run([sys.executable,"-c",code],capture_output=True,timeout=15).returncode == 0
