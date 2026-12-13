"""OpenAI-compatible model adapter for Groq and optional OpenAI access."""

from langchain_openai import ChatOpenAI
from langchain_core.rate_limiters import InMemoryRateLimiter
from pydantic import SecretStr

from .config import model_key_name, model_name, model_provider, require_credentials


# Shared across runs in this process. Keep small batches below the free token budget.
_groq_rate_limiter = InMemoryRateLimiter(
    requests_per_second=1 / 15, check_every_n_seconds=0.1, max_bucket_size=1,
)


def language_model():
    provider = model_provider()
    key, = require_credentials(model_key_name())
    name = model_name()
    options = {}
    if provider == "groq":
        options["max_tokens"] = 2048
        options["rate_limiter"] = _groq_rate_limiter
        if name.startswith("openai/gpt-oss"):
            options["reasoning_effort"] = "low"
    return ChatOpenAI(
        model=name, api_key=SecretStr(key),
        base_url="https://api.groq.com/openai/v1" if provider == "groq" else "https://api.openai.com/v1",
        timeout=60, max_retries=2 if provider == "groq" else 1, temperature=0,
        use_responses_api=False,
        metadata={"provider": provider, "mode": "cloud"},
        **options,
    )


def structured_model(model, schema):
    return model.with_structured_output(schema, method="json_schema", strict=True)
