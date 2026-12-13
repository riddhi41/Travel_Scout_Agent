"""Root environment loading, LLM configuration, and secret-safe errors."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


class ConfigurationError(ValueError):
    """An actionable configuration error containing names, never secret values."""


class ModelError(RuntimeError):
    """An already-sanitized model failure safe to show in the UI."""


def credential(name):
    value = os.getenv(name, "").strip()
    return "" if not value or value.startswith("your_") else value


def require_credentials(*names):
    missing = [name for name in names if not credential(name)]
    if missing:
        raise ConfigurationError(
            "Missing credentials: " + ", ".join(missing) + ". Set them in the root .env and restart."
        )
    return tuple(credential(name) for name in names)


def model_provider():
    provider = os.getenv("LLM_PROVIDER", "groq").strip().lower()
    if provider not in {"groq", "openai"}:
        raise ConfigurationError("LLM_PROVIDER must be groq or openai. Update the root .env and restart.")
    return provider


def model_key_name():
    return "GROQ_API_KEY" if model_provider() == "groq" else "OPENAI_API_KEY"


def model_name():
    if model_provider() == "groq":
        return os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-20b"
    return os.getenv("OPENAI_MODEL", "").strip() or "gpt-4.1-mini"


def model_label():
    return "Groq" if model_provider() == "groq" else "OpenAI"


def live_configuration_issues():
    issues = []
    try:
        require_credentials(model_key_name())
    except ConfigurationError as exc:
        issues.append(str(exc))
    try:
        require_credentials("ADZUNA_APP_ID", "ADZUNA_APP_KEY")
    except ConfigurationError as exc:
        message = str(exc)
        if not any(os.getenv(name, "").strip() for name in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")):
            message += " Adzuna is unavailable; job retrieval uses public Ashby live boards."
        issues.append(message)
    return issues


def failure_category(exc):
    """Never serialize an upstream exception, URL, body, headers, or client."""
    status = getattr(exc, "status_code", None)
    if status is None and getattr(exc, "response", None) is not None:
        status = exc.response.status_code
    categories = {
        400: "invalid request", 401: "authentication rejected", 402: "payment or usage credits required", 403: "permission denied",
        404: "resource or model not found", 422: "invalid request", 429: "rate limited",
    }
    if isinstance(status, int):
        category = categories.get(status, "upstream server error" if status >= 500 else "HTTP error")
        return f"{category} (HTTP {status})"
    name = type(exc).__name__
    if "Timeout" in name:
        return "request timed out"
    if "Connect" in name or name in {"ProxyError", "NetworkError", "RemoteProtocolError"}:
        return "network connection failed"
    if isinstance(exc, ConfigurationError):
        return "invalid or missing configuration"
    return "invalid response or client error"


def retryable_model_output(exc):
    """Groq reports malformed model output as HTTP 400, unlike bad configuration."""
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, dict) else {}
    return (
        model_provider() == "groq"
        and getattr(exc, "status_code", None) == 400
        and isinstance(error, dict)
        and error.get("code") in {"tool_use_failed", "json_validate_failed"}
    )


def model_failure(exc):
    if isinstance(exc, (ConfigurationError, ModelError)):
        return str(exc)
    label = model_label()
    status = getattr(exc, "status_code", None)
    if status is None and getattr(exc, "response", None) is not None:
        status = exc.response.status_code
    if status in {401, 403}:
        return f"{label} authentication or access failed (HTTP {status}). Check {model_key_name()} and account permissions."
    if status == 429:
        body = getattr(exc, "body", None)
        error = body.get("error", body) if isinstance(body, dict) else {}
        if isinstance(error, dict) and (error.get("code") == "insufficient_quota" or error.get("type") == "insufficient_quota"):
            return f"{label} quota is exhausted (HTTP 429: insufficient_quota). Check API billing and available credits."
        return f"{label} rate limit reached (HTTP 429). Wait for the account's request/token allowance to reset, then retry."
    if status == 413:
        return f"{label} request exceeds the account's token limit (HTTP 413). Reduce the analysis batch size."
    if status == 404:
        variable = "GROQ_MODEL" if model_provider() == "groq" else "OPENAI_MODEL"
        return f"{label} model is unavailable (HTTP 404). Check {variable} and account access."
    if retryable_model_output(exc):
        return f"{label} returned invalid tool or structured output (HTTP 400). Retry this step."
    category = failure_category(exc)
    if category == "network connection failed":
        return f"{label} is unreachable. Check the network and retry."
    if category == "request timed out":
        return f"{label} request timed out. Retry this step."
    return f"{label} request failed: " + category + "."


class CredentialLogFilter(logging.Filter):
    def filter(self, record):
        # HTTPX includes authenticated Adzuna URLs in request diagnostics.
        return False


for logger_name in ("httpx", "httpcore", "openai._base_client"):
    logging.getLogger(logger_name).addFilter(CredentialLogFilter())
