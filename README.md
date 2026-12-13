# Talent Market Scout

Scout turns a role and location into a hiring brief with source links. It reports posting volume, recent demand, leading employers, salary disclosure, annual pay quartiles and skill frequency. Download Markdown for a client or JSON for further analysis.

[Dynamic search verification](DYNAMIC-UPGRADE.md) ? [Core implementation](IMPLEMENTATION.md) ? [Design notes](WRITEUP.md) · [Clear example](samples/clear/brief.md) · [Clarified example](samples/ambiguous/brief.md) · [Narrated walkthrough](Walkthrough.mp4)

![Scout hiring form](docs/scout.png)

## Run locally

Use Python 3.12 and one server process. No JavaScript build or external assets are needed.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\run.cmd
```

**macOS or Linux**

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open [the app](http://127.0.0.1:8000) or [the API playground](http://127.0.0.1:8000/docs). On Windows with dependencies already installed, double-click **run.cmd**.

1. Try **Product Manager** in **San Francisco** to run straight through.
2. Try **Engineer** in **New York**, then answer **Software Engineer**. Enable **Review search plan first** to edit the search before fetching.
3. Expand **Run notes** and **Posting evidence** in the result. A posting can be checked against its original URL even though the role may have closed since capture.

## Choose a data source

New browser sessions default to **Live search**. A saved choice is respected. **Snapshot** runs the graph with deterministic matching and saved skill mentions. It makes no model calls. The bundled dataset contains 1,590 real listings collected on 12 December 2026 from the public [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api) for Cohere, Linear, Notion, OpenAI, Perplexity, Ramp and Replit. The snapshot omits full descriptions. These employers disproportionately represent higher-paying US technology firms.

**Live search** uses current Adzuna or public Ashby data and the configured AI provider for planning, tool selection, and posting analysis. Up to 4,000 characters per posting description are sent to the configured model. Failed live model requests produce clear errors; they do not substitute mock postings, keyword analysis, or Snapshot results. **Snapshot** remains an explicitly selected offline mode.

### Groq configuration

The default provider is Groq. Create a private key in the [Groq console](https://console.groq.com/keys) and set the project-root `.env`:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-20b
```

The existing `langchain-openai` client uses Groq's OpenAI-compatible endpoint at `https://api.groq.com/openai/v1`. It sends only `GROQ_API_KEY` to Groq; stored OpenAI or Ollama keys are not used for Groq requests. No new SDK, local model download, or UI redesign is needed. `run.cmd` starts the web application directly.

The default model supports tool calling and strict JSON-schema responses, followed by the existing Pydantic and evidence validation. Planning, tool selection, and structured analysis are separate requests. Groq analysis uses two postings per batch and two graph workers (streaming reserves one worker for progress events) to fit smaller account limits. Groq requests share a process-wide limiter of four requests per minute without bursts. Each request caps output at 2,048 tokens, with low reasoning effort for GPT-OSS models. The SDK retries transient failures up to twice and honors supported retry headers; exhausted limits still produce explicit errors. A free account is rate limited, not unlimited. Large runs take longer (for example, 50 postings require about 25 analysis calls) and may still require waiting for account allowances to reset. This pacing limits requests, not exact token usage; account-wide usage by other applications also counts.

OpenAI remains an explicit option: set `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, and optionally `OPENAI_MODEL` (default `gpt-4.1-mini`). Provider selection never silently falls back to another API, keyword analysis, or mock results. Existing Ollama settings are ignored. Missing keys, authentication failures, unavailable models, quota/rate limits, oversized requests, and network failures produce safe errors. Snapshot and saved examples remain available independently.

After editing `.env`, restart the application. See the [verification report](INTEGRATION-VERIFICATION.md) for actual request results. Provider references: [OpenAI compatibility](https://console.groq.com/docs/openai), [structured outputs](https://console.groq.com/docs/structured-outputs), and [account limits](https://console.groq.com/docs/rate-limits).

To search a broader market, set both `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` in the same file. This replaces the live board source with [Adzuna job search](https://developer.adzuna.com/docs/search). The country endpoint is selected from each resolved request. An old `ADZUNA_COUNTRY` variable is ignored. Unsupported markets return an explicit limitation. Adzuna uses up to 50 results per selected title per round and may provide only a description excerpt. Keep credentials out of source control.

The web app and standalone integrations load the project-root `.env` with `python-dotenv`; existing process environment values take precedence. `.env.example` contains placeholders only, and `.env` is ignored by Git. Missing selected-provider credentials appear explicitly in configuration issues and block live runs. If both Adzuna values are blank, public Ashby retrieval remains available with an explicit configuration notice. A partial Adzuna configuration returns a missing-variable error instead of switching providers. Failed live calls never select the saved snapshot.

To make real API requests and print only credential-presence flags, result counts and safe failure categories, run `python -m scout.verify_integrations` (Windows: `.\.venv\Scripts\python.exe -m scout.verify_integrations`). It checks the selected model's structured output, tool calling and batch schema, Adzuna search, and all seven Ashby boards. Add `--model-only` to test only the configured model. A nonzero exit means at least one check failed or only partially passed. Ordinary `pytest` tests disable `.env` loading and do not verify live service availability. See [the live verification report](INTEGRATION-VERIFICATION.md).

Roles and locations are free text. GeoNames supplies city aliases, countries and administrative regions. Original input and resolved geography are stored separately. Ambiguous names prompt for clarification. A dominant city match requires at least five times the next candidate's population, and that assumption appears in the report. States and regions require a scope confirmation. Unlisted localities and named metropolitan areas can be searched with an explicit country, using exact location labels from postings and an explicit limitation. Their boundaries are not inferred. Read [data provenance and attribution](data/README.md).

The form supports Entry Level, Junior, Mid-Level, Senior, Lead, Director, Executive and Any. Workplace filtering distinguishes Remote, Hybrid and On-site. Structured fields, explicit text and experience requirements are used. Unknown classifications are excluded when a preference is selected.

Only advertised salaries in the selected currency support the recommendation. Additional currencies are shown in separate sections. There is no exchange-rate conversion. Search broadening retains the geographic scope and changes titles or date ranges, with at most two additional attempts.

Progress is streamed from actual graph node starts. Pay analysis and skill extraction occur together in each batch. Opening a sample or a history entry reads the saved report without fetching jobs.

## How it works

```mermaid
flowchart LR
  A[Intake] --> B{Validate request}
  B -->|Unclear| C[Clarify and interrupt]
  C -->|Resume| B
  B -->|Clear| P[Plan search]
  P -->|Review enabled| D[Edit plan and interrupt]
  D -->|Resume| E[Fetch]
  P -->|Skip review| E
  E --> U[Deduplicate]
  U --> V{Evaluate results}
  V -->|Below target and retries remain| R[Broaden]
  R --> E
  V -->|Enough or exhausted| F[Dispatch]
  F -->|Send analysis batches| G[Analyse]
  G --> H[Validate brief]
  F -->|Empty| H
```

- [Graph](scout/graph.py) owns routing. The model can suggest synonyms and call a LangChain tool with a subset of approved titles. The primary title stays required when the model chooses a search. After earlier results the model can decline further tool calls, with that decision disclosed. Plan defaults are 25 postings over 30 days. Two expansions can double then quadruple the period, capped at 365 days. Location and explicit filters stay fixed.
- [Sources](scout/jobs.py) filter title tokens, seniority, location, dates and workplace. Source IDs are retained. The newest row wins on duplicate source ID, URL or identical normalized employer, title and location. A timeout, rate limit or server error gets one bounded transport retry. A long Retry-After defers that call. Search failures appear in run notes.
- [Analysis](scout/graph.py) validates a structured model result for every batch index. Each extracted skill must occur in the supplied excerpt. The graph retries invalid output once and stops with an explicit error if validation still fails. Model screening can reduce the sample after the search threshold is met.
- [Reporting](scout/report.py) calculates metrics in Python and validates a [Pydantic brief](scout/schema.py). Both exports use the same object. Disclosure includes partial pay. Comparable pay requires an ordered, positive, complete base range in the chosen currency. Annualize hourly, weekly and monthly figures by 2,080, 52 and 12 respectively. No FX conversion. Adzuna predictions are excluded. Percentiles use linear interpolation over annual midpoints. The recommended band is the middle 50%, withheld below three comparable postings.
- [Server](app.py) validates answers and checks each pause token before passing `Command(resume=...)` to the original thread. A token-checked recovery endpoint restores paused dialogs after browser refresh. Execution failures preserve the checkpoint for retry. Completed checkpoints are deleted. Interrupted threads are in process memory and disappear on restart. Brief history, source and currency preferences live in the browser. Clear history on shared machines.

## Confidence and hiring outlook

Confidence describes evidence within the search. Demand uses all matches, pay uses comparable ranges, and skills use postings with at least one extracted skill. The denominator is all retained postings.

| Tag | Rule | Rationale |
| --- | --- | --- |
| High | At least 30 supporting rows and 60% coverage | A majority of the sample contributes and individual ads carry less weight. |
| Medium | At least 10 rows and 25% coverage | A visible pattern may still reflect selective disclosure. |
| Low | Otherwise | Small counts or poor coverage make extrapolation risky. |

High is capped at Medium for missed targets, source or model warnings, fewer than three known employers, or a single employer above 50%. These thresholds are heuristics. The outlook is **Hard to fill** with 50+ ads, 10+ new in seven days and at least four employers. Otherwise 10+ ads and two employers indicate **Competitive**. With at least five remaining ads and no errors, limited competing demand suggests **Favourable**. Very thin or failed searches carry a provisional **Competitive** planning label with an explicit warning. Candidate supply and time to hire are unobserved.

## Verification and maintenance

From the activated virtual environment, run the following commands as needed.

```sh
python -m pytest -q
python -m scout.samples
```

Tests cover graph resumes, edited plans, stale tokens, sparse data, mixed currencies and periods, 225 matches, malformed output, rate limiting and the real LangChain adapter with a scripted HTTP transport. Tests require no paid calls. To **replace** the bundled snapshot, run `python -m scout.jobs` with internet access, regenerate samples and restart. Results will change.

This is a local demo. There is no user authentication, shared durable checkpointer, per-user quota or background queue. Avoid exposing it directly on the internet. Alias and keyword matching can miss niche roles or count incidental mentions. Deduplication can merge distinct openings, published dates may reflect reposts, and multi-location pay may cover several markets. The [Lucide license](web/lucide-LICENSE.txt) covers the interface icons.
