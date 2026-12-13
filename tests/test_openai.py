"""Configuration checks are separate from real API verification."""
import httpx
import pytest
from openai import APIStatusError
from scout.config import model_failure
from scout.llm import language_model


def test_openai_default_and_safe_representation(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-private-secret")
    model = language_model()
    assert model.model_name == "gpt-4.1-mini"
    assert model.openai_api_key.get_secret_value() == "test-only-private-secret"
    assert "test-only-private-secret" not in repr(model)


def test_configured_model(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    assert language_model().model_name == "test-model"


@pytest.mark.parametrize("status,expected", [(401,"authentication"),(403,"authentication"),(404,"unavailable"),(429,"rate limit")])
def test_safe_http_errors(status, expected):
    error = APIStatusError("private-body", response=httpx.Response(status, request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions")), body={})
    message = model_failure(error)
    assert expected in message and str(status) in message
    assert "private-body" not in message
