# Groq integration verification

Tested on 13 December 2026 (Asia/Calcutta). Current provider: **Groq Cloud**, model **openai/gpt-oss-20b**, using the existing OpenAI-compatible LangChain client. Real successful responses, not configuration or offline fixtures, establish the statuses below.

| Integration / check | Status and evidence |
| --- | --- |
| Groq planning | Verified: actual API response validated against SearchAdvice. |
| Groq tool calling | Verified: actual search_jobs call with valid titles and location arguments. |
| Groq structured analysis | Verified: actual Batch response validated, including explicit Python/SQL extraction in the standalone checker. |
| Full live brief | Verified through the application's real HTTP handlers using FastAPI TestClient and real external APIs: Rust Developer in London, GBP, live mode, review enabled. Approved one title and target 1; retrieved 1 real Adzuna posting, analysed 1, and produced a brief with 1 evidence record. All nine resumed progress stages completed, including report generation. This is a small-market workflow test, not proof of large-volume free-tier throughput. |
| Adzuna | Verified separately: 50 Software Engineer postings for London. Existing adapter unchanged. |
| Ashby | Verified separately: all seven boards succeeded, totaling 1,590 postings. Existing adapter unchanged. |
| Running localhost app | HTTP 200 at http://127.0.0.1:8000; configuration reports Groq and a configured model. The final server also completed a streamed Snapshot brief. |

Ashby counts: Notion 172, Ramp 185, Linear 30, OpenAI 904, Replit 36, Cohere 117, Perplexity 146. The OpenAI entry is an Ashby jobs board, not an OpenAI inference request. The standalone full integration check ran at 14:26:23 IST; subsequent live workflow testing verified the final request pacing and prompt changes.

## Changes

- `scout/config.py`: explicit Groq/OpenAI selection, provider-specific key/model validation, controlled errors, and classification of retryable malformed model outputs.
- `scout/llm.py`: existing ChatOpenAI client connects to Groq's endpoint using only GROQ_API_KEY; strict JSON schemas, low GPT-OSS reasoning effort, output cap, and shared request pacing. No new SDK dependency was needed.
- `scout/graph.py`: two-posting Groq analysis batches; JSON-only prompts separated from tool-selection prompts; bounded retries for Groq invalid-output errors. No silent provider, keyword, or mock fallback.
- `app.py`: provider status and two Groq graph workers. Custom streaming reserves one worker for its wait task, so one worker would deadlock. A regression test now verifies streamed completion with a bounded subprocess timeout.
- `web/app.js`: provider/status wording only; existing layout and workflows preserved.
- `scout/verify_integrations.py`: real checks for the selected provider, with safe credential presence/equality flags only.
- `.env.example`, `README.md`, this report: configuration, setup, execution, and results.
- `.env`: only LLM_PROVIDER was switched to groq; credential values were preserved. GROQ_MODEL defaults to openai/gpt-oss-20b when absent.
- `tests/conftest.py`, `tests/test_groq.py`: credential isolation, provider authentication contract, missing credentials, safe failures, bounded retries, request pacing, and streaming regression coverage. Existing OpenAI tests remain.

The UI, review checkpoints, geographic filtering, report calculations, Adzuna/Ashby adapters, and explicit Snapshot mode remain intact. OpenAI remains available by explicitly selecting LLM_PROVIDER=openai; Groq never silently switches to it.

## Free-tier limits and resolved failures

The actual Groq response headers reported an 8,000-token-per-minute allowance. Initial larger live runs exposed three issues: a single-worker streaming deadlock, an invalid tool generation during JSON-only analysis (HTTP 400 tool_use_failed), and token-rate exhaustion (HTTP 429). The worker configuration and conflicting prompt instructions were corrected. Malformed-output errors receive one graph retry; permanent authentication/configuration errors remain explicit.

The final Groq client shares a non-bursting four-request-per-minute limiter within one application process, analyses two postings per request, and caps output at 2,048 tokens. The SDK can retry transient requests twice. This limits requests rather than exact tokens, so long descriptions, multiple processes, or other account usage can still exceed token allowances. A 50-posting analysis needs around 25 model calls and can take several minutes. Large-volume generation was not reverified after pacing; the final complete live success used the one-posting search described above. Remaining rate limits are reported clearly without fabricated results.

## Validation and credentials

- **112 regression tests passed**, with one existing Starlette/AnyIO deprecation warning.
- Dependency check: **No broken requirements found.**
- The root environment is loaded with python-dotenv; process environment values take precedence.
- GROQ_API_KEY and both Adzuna credentials matched the root .env during real verification; only boolean flags were printed.
- .env remains ignored by the existing .env* rule and untracked in Git's index. No commit was created.
- A private comparison found no configured credential values in checked source, tests, template, or documentation.
- Offline unit fixtures and failure transports are not counted as live API verification.

## Run

Open http://127.0.0.1:8000 and refresh an already-open page. Choose Live search for Groq analysis, or Snapshot for offline use. Start future sessions with run.cmd. Restart after changing .env.

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-20b
```

Never paste the real key into reports or source code. Repeat real verification with:

```powershell
.\.venv\Scripts\python.exe -m scout.verify_integrations --model-only
.\.venv\Scripts\python.exe -m scout.verify_integrations
```

Provider references: [OpenAI-compatible endpoint](https://console.groq.com/docs/openai), [structured outputs](https://console.groq.com/docs/structured-outputs), [tool calling](https://console.groq.com/docs/tool-use/overview), [rate limits](https://console.groq.com/docs/rate-limits).
