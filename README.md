# Talent Market Scout

Scout turns a role and location into a hiring brief with source links. It reports posting volume, recent demand, leading employers, salary disclosure, annual pay quartiles and skill frequency. Download Markdown for a client or JSON for further analysis.

[Design notes](WRITEUP.md) · [Clear example](samples/clear/brief.md) · [Clarified example](samples/ambiguous/brief.md) · [Narrated walkthrough](Walkthrough.mp4)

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

The top-right selector defaults to **Snapshot**. It runs the graph with deterministic matching and saved skill mentions. It makes no model calls. The bundled dataset contains 1,590 real listings collected on 12 December 2026 from the public [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api) for Cohere, Linear, Notion, OpenAI, Perplexity, Ramp and Replit. The snapshot omits full descriptions. These employers disproportionately represent higher-paying US technology firms.

**Live search** fetches current listings from these boards without credentials. For model-assisted search and analysis, copy `.env.example` to `.env`, set `OPENAI_API_KEY`, restart the server and select **Live search**. The configured chat model must support tool calls and structured output. The default is `gpt-4.1-mini`. Requests and up to 4,000 characters per job description are sent to the provider. Charges may apply. Without a key, live mode uses the same deterministic analysis as the snapshot.

To search a broader market, set both `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` and choose `ADZUNA_COUNTRY` in the same file. This replaces the live board source with [Adzuna job search](https://developer.adzuna.com/docs/search). Use `in` for India, `us` for the United States, or another code listed in `scout/jobs.py`. Match the currency dropdown to the market. Adzuna uses the first 50 results per selected title per round and may supply only a description excerpt. Keep credentials out of source control.

## How it works

```mermaid
flowchart LR
  A[Intake] --> B{Clear request?}
  B -->|No| C[Clarify and interrupt]
  C -->|Resume| B
  B -->|Review enabled| D[Edit plan and interrupt]
  D -->|Resume| E[Search and deduplicate]
  B -->|Clear, no review| E
  E -->|Below target, fewer than 3 rounds| E
  E -->|Ready| F[Dispatch]
  F -->|Send batches of 24| G[Analyse]
  G --> H[Validate brief]
  F -->|Empty| H
```

- [Graph](scout/graph.py) owns routing. The model can suggest synonyms and call a LangChain tool with a subset of approved titles. The primary title stays required. Plan defaults are 25 postings over 30 days. Two expansions can double then quadruple the period, capped at 365 days. Location and explicit filters stay fixed.
- [Sources](scout/jobs.py) filter title tokens, seniority, location, dates and workplace. The newest row wins on duplicate URL or identical normalized employer, title and location. A timeout, rate limit or server error gets one bounded transport retry. A long Retry-After defers that call. Search failures appear in run notes.
- [Analysis](scout/graph.py) validates a structured model result for every batch index. Each extracted skill must occur in the supplied excerpt. The graph retries invalid output once before a labeled fallback. Model screening can reduce the sample after the search threshold is met.
- [Reporting](scout/report.py) calculates metrics in Python and validates a [Pydantic brief](scout/schema.py). Both exports use the same object. Disclosure includes partial pay. Comparable pay requires an ordered, positive, complete base range in the chosen currency. Annualize hourly, weekly and monthly figures by 2,080, 52 and 12 respectively. No FX conversion. Adzuna predictions are excluded. Percentiles use linear interpolation over annual midpoints. The recommended band is the middle 50%, withheld below three comparable postings.
- [Server](app.py) validates answers and checks each pause token before passing `Command(resume=...)` to the original thread. Completed checkpoints are deleted. Interrupted threads are in process memory and disappear on restart. Brief history, source and currency preferences live in the browser. Clear history on shared machines.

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
