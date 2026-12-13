# Dynamic search verification

Completed locally on 13 December 2026. GitHub publication was cancelled at the user's request.

## Implemented

- Retained the existing form, layout, colours, brand, graph and approval workflow.
- Removed the role-specific title-variant table. Any free-text role reaches the agent. The configured model can propose relevant variants. Without a model, the original title is used and date expansion remains available.
- Replaced the small city alias table with GeoNames city aliases, countries and 3,865 administrative regions. Requested geography remains separate from its resolution in state, plans and run notes.
- Added ambiguity questions, state/region scope confirmation, country qualifiers, country searches, continent filtering and remote eligibility matching. Explicit country and region qualifiers take precedence over unqualified city matches.
- Routed Adzuna requests by the resolved country, independent of any old ADZUNA_COUNTRY setting. Returned postings undergo geographic filtering even when the API already applied a location query.
- Kept the two-retry limit. Searches never add nearby locations silently.
- Added Junior, Director and Executive preferences. Display labels include Entry Level, Mid-Level and Any. Filters use structured workplace values, explicit wording and experience requirements. Unknown classifications are excluded when that preference is requested, with a limitation in the report.
- Preserved each salary's original currency, bounds and period. Selected-currency recommendations remain separate from additional per-currency statistics. No conversion rates are invented or used.
- Added actual graph execution events over a streaming endpoint. The existing progress dialog displays node-start events. Compensation and skills are one real batch-analysis stage.
- Labeled sample reports explicitly. History keeps different role/location reports separately, shows their source and date, and reopens the stored report without searching. Exports use the currently selected report.

## Verification

The Python suite has 72 passing tests. It includes all eight requested combinations, the previous 225-posting batch test, real LangChain tool serialization against scripted responses, mixed currencies, geographic rejection, and streamed pause/resume.

| Requested role | Location | Resolved country | Automated result |
| --- | --- | --- | --- |
| Data Analyst | Bangalore | India | Passed |
| Product Manager | Mumbai | India | Passed |
| Software Engineer | London | United Kingdom | Passed |
| Civil Engineer | Texas | United States | Passed after whole-state confirmation |
| Marketing Manager | New York | United States | Passed |
| Business Analyst | Pune | India | Passed |
| Data Scientist | Singapore | Singapore | Passed |
| UX Designer | Toronto | Canada | Passed |

These tests use synthetic API fixtures and assert that unrelated locations are excluded. Fixtures are never used by live application searches.

Live Ashby searches returned 11 matching Software Engineer postings in London, zero Data Analyst postings in Bangalore, and zero Data Scientist postings in Singapore. Each report retained the actual country resolution and disclosed the limited source coverage. No Indian sample was added because a reliable matching dataset was not found.

The Chrome integration check covers preference controls, a Mumbai request, clarification, page-refresh recovery, the same thread, plan review, downloads, distinct history entries, and sample viewing without a new search.

## Files

Added scout/geography.py, scout/filters.py, data/regions.json, data/README.md, tests/test_dynamic.py and this report.

Modified app.py, scout/schema.py, scout/graph.py, scout/jobs.py, scout/report.py, web/index.html, web/app.js, requirements.txt, .env.example, tests/test_provider.py, tests/browser-smoke.cjs, README.md and IMPLEMENTATION.md. Both saved sample reports and the source ZIP were regenerated.

## Limits and configuration

Public Ashby access covers seven technology employers, so many occupations and locations will have few or no matches. Setting ADZUNA_APP_ID and ADZUNA_APP_KEY enables the broader jobs API. Adzuna country selection is automatic. Unsupported country markets return an explicit limitation.

Set OPENAI_API_KEY to enable model-assisted planning, tool selection and skill analysis in Live mode. OPENAI_MODEL defaults to gpt-4.1-mini. Neither OpenAI nor Adzuna credentials were configured during this verification, so paid model calls and authenticated Adzuna requests remain unverified against their live services.

GeoNames covers cities above 15,000 people and first-level administrative regions in this configuration. Smaller places or named metropolitan areas can be searched with an explicit country even when absent from the gazetteer. They use exact area labels in postings and disclose the unverified geography. The app does not silently replace a requested metro area with its central city. A five-to-one population rule selects a dominant unqualified city match, with that assumption recorded. Explicit qualifiers always narrow the candidates.

Seniority and workplace interpretation is conservative and can miss postings. A requested Remote city scope stays that city. Remote worldwide includes only ads explicitly offering worldwide eligibility. No nearby-area expansion or currency conversion is performed.

MemorySaver checkpoints expire on server restart. Run one server process. New browser sessions default to Live search, and a user's saved data-source choice remains respected.

## Run locally

```powershell
.\run.cmd
```

The app opens at http://127.0.0.1:8000. Run the Python tests with .\.venv\Scripts\python.exe -m pytest -q. The browser test uses Node, Playwright and Chrome with the server running.
