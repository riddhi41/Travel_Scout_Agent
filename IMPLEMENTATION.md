# Core implementation report

Verified on 13 December 2026. The subsequent dynamic upgrade is documented in [DYNAMIC-UPGRADE.md](DYNAMIC-UPGRADE.md).

## 1. Existing functionality retained

The project already used LangGraph StateGraph, a typed state, MemorySaver, interrupt and Command resume. It contained real Ashby and optional Adzuna connectors, a LangChain search tool, model-assisted title selection and analysis, parallel Send batches of 24, salary calculations, keyword aliases, Pydantic reports and matching JSON/Markdown exports. The web form, approval dialog, downloads, history and visual design remain in place.

The baseline suite contained 18 passing tests. Snapshot mode remains an explicitly labeled offline demonstration based on real saved listings. Model calls are enabled by selecting live mode with a configured OpenAI key.

## 2. Added and fixed

- Separated search planning, fetching, deduplication, results evaluation and broadening into graph nodes. Conditional edges govern both required decisions.
- Added an explicit retry counter and query history. Additional attempts stop at two. Repeated title/date queries are skipped when the date window cannot expand.
- Changed model tool selection to automatic tool choice. The model selects approved variants and can stop after reviewing prior attempts. Invalid calls get one retry followed by a disclosed deterministic search.
- Expanded plans with seniority, workplace, currency and calendar dates. These preferences survive clarification and plan edits.
- Reassess model-detected ambiguity after clarification and supply the previous answers to the model.
- Preserve source and posting IDs through analysis. Deduplicate by source ID, canonical URL and normalized title/company/location. URL cleanup now preserves job identifiers in query strings.
- Retain postings with missing URLs, missing dates and unusable pay. Unknown dates are excluded from recency counts and disclosed as a date-filter limitation. Invalid pay cannot become a salary statistic.
- Attach supporting evidence to each insight. Run notes record the original and resolved requests, retrieved matching rows including repeats, unique candidates before screening, unique postings analysed, actual retries and limitations.
- Normalize custom skill casing and roadmap variants across batches. Salary calculations use the complete merged posting population.
- Contain connector failures as partial evidence. Unexpected execution failures return a sanitized HTTP error and preserve checkpoints for retry.
- Recover a pending clarification or approval after browser refresh through a token-checked endpoint. Keep the same thread and original state.

## 3. Files

Modified application files are app.py, scout/graph.py, scout/jobs.py, scout/report.py, scout/schema.py, scout/skills.py and web/app.js.

Added tests/test_core_requirements.py and tests/browser-smoke.cjs. Regenerated the JSON and Markdown files in samples/clear and samples/ambiguous. Updated README.md and this report, and refreshed Talent-Market-Scout.zip.

The original narrated video predates this backend revision. It still illustrates the main user workflow, but the graph now has more explicit nodes.

## 4. Requirements covered

| Requirement | Implementation and verification |
| --- | --- |
| Typed intake and preferences | Request, Plan and State schemas carry all five hiring fields. |
| Targeted clarification | Rules plus structured model advice, 1–2 questions, real interrupt, same-thread Command resume and checkpoint assertions. |
| Search planning | Model-suggested variants, explicit planning node, date range, target and preserved filters. |
| Real tools | Public Ashby API verified live. LangChain @tool bound to ChatOpenAI verified using a scripted HTTP transport. Adzuna adapter retained and tested with fixtures. |
| Deduplication | Dedicated node and source IDs, URL and normalized-field comparisons. |
| Sufficiency and retry routing | Dedicated evaluation node, conditional edges, maximum two expansions and repeated-query suppression. |
| Demand, pay and skills | Deterministic aggregation over unique evidence, currency isolation, annualisation, quartiles and per-posting skill sets. |
| Large datasets | Send batches of 24, four concurrent workers in the HTTP app, tested with 225 postings. |
| Structured reports | Pydantic brief, confidence rules, evidence, recommendations, one outlook and audit notes. Both exports derive from the same instance. |
| Failure handling | Missing fields, malformed API data, empty results, timeouts, rate limits, invalid model output, stale tokens and recoverable execution failures tested. |
| Frontend integration | Existing form, clarification, review, report, exports and history verified in Chrome. |

## 5. Incomplete verification and limitations

No OpenAI key or Adzuna credentials were present. A paid live LLM execution and authenticated Adzuna request therefore remain unverified. The real LangChain OpenAI adapter was exercised against a mock HTTP server, including structured outputs and tool-call decoding. This does not establish the quality of live model answers.

The application is usable with live Ashby data and clearly labeled keyword analysis without credentials. To exercise its AI path, configure OPENAI_API_KEY and select Live search.

MemorySaver survives pauses and HTTP retries while the server runs. It does not survive a server restart. Restarted threads receive an expiry message. The local server uses one worker.

Seven technology employers provide limited market coverage. Unknown publication dates are retained with a limitation. Adzuna uses up to 50 results per title per round. Description excerpts and keyword fallback can omit skills or count incidental mentions. The search sufficiency decision uses filtered title matches before model screening, so later exclusions may reduce the final count. That reduction is disclosed. Deduplication by identical company/title/location may merge separate openings.

Salary statistics describe annualized advertised range midpoints, including ranges spanning several locations. They do not estimate individual salaries. The hiring outlook is a documented demand heuristic. Job ads cannot establish candidate supply or time to hire.

## 6. Tests and actual results

- Baseline Python suite — 18 passed.
- Final Python suite — 31 passed, three dependency warnings. The warnings concern Starlette's deprecated AnyIO alias and Pydantic serialization in the scripted OpenAI response tests.
- Ruff checks over app.py, scout and tests — passed.
- Chrome smoke test — passed form submission, clarification, page-refresh recovery on the same thread, plan approval, rendering, JSON and Markdown downloads, and history.
- Public Notion API — 172 validated records, no connector issues.
- Live HTTP application request for Software Engineer in San Francisco — 25 matching rows, 25 unique candidates, 25 analysed, zero additional retries. Keyword analysis was used because no model key was configured.
- Salary aggregation regression — annual, monthly and hourly inputs produced a median of 25,000 and quartiles of 17,500 and 32,500 in the selected currency. A different currency and missing pay were excluded. These figures are synthetic test fixtures, not market claims.

Run the Python suite with the following command.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The browser test needs Node, Playwright and Chrome, plus the running local server.

```sh
node tests/browser-smoke.cjs
```

## 7. Environment

Copy .env.example to .env and configure credentials locally.

| Variable | Purpose |
| --- | --- |
| OPENAI_API_KEY | Enables model planning, tool selection and batch analysis in Live mode. |
| OPENAI_MODEL | Optional model override, default gpt-4.1-mini. Requires structured output and tool calling. |
| ADZUNA_APP_ID and ADZUNA_APP_KEY | Together select Adzuna for live job searches. Optional when using public Ashby boards. |
| Adzuna country routing | Resolved automatically from each request. The old ADZUNA_COUNTRY setting is ignored. |

Restart the server after environment changes. API keys remain excluded by .gitignore. The user's request and job excerpts are sent to the configured model when AI mode is enabled.

## 8. Run

The updated application is running at http://127.0.0.1:8000.

```powershell
.\run.cmd
```

Alternatively, from the project directory run the server directly.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

For a fresh checkout, create a Python 3.12 virtual environment and install requirements.txt first. Setup details are in README.md.
