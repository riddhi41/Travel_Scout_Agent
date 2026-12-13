"""Keep ordinary regression tests independent of developers' real API credentials.

Live checks are explicitly run with python -m scout.verify_integrations.
"""

import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["LLM_PROVIDER"] = "openai"
for name in ("OLLAMA_BASE_URL", "OLLAMA_MODEL", "OLLAMA_TIMEOUT", "OPENAI_MODEL", "OPENAI_BASE_URL", "GROQ_MODEL"):
    os.environ.pop(name, None)
for name in ("GROQ_API_KEY", "OPENAI_API_KEY", "OLLAMA_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
    os.environ.pop(name, None)
