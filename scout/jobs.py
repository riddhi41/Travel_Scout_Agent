"""Public Ashby boards, a compact replay, and optional Adzuna search."""

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import lru_cache
from pathlib import Path

import httpx
from langchain.tools import tool

from .schema import Posting
from .skills import keywords

ROOT = Path(__file__).resolve().parents[1]
BOARDS = ["Notion", "Ramp", "Linear", "OpenAI", "Replit", "Cohere", "Perplexity"]
CURRENCIES = {
    "us": "USD",
    "in": "INR",
    "gb": "GBP",
    "ca": "CAD",
    "au": "AUD",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "sg": "SGD",
    "nz": "NZD",
}
LEVELS = {
    "Entry": r"junior|jr|entry|graduate|intern|early career",
    "Mid": r"mid|intermediate|ii",
    "Senior": r"senior|sr|iii|staff|principal",
    "Lead": r"lead|principal|head|director|manager",
}
PLACES = {
    "nyc": "new york",
    "new york city": "new york",
    "sf": "san francisco",
    "bengaluru": "bangalore",
    "usa": "united states",
    "us": "united states",
    "uk": "united kingdom",
    "tx": "texas",
    "ny": "new york",
    "ca": "california",
}


def provider(mode):
    if mode == "snapshot":
        return "Ashby snapshot"
    if os.getenv("ADZUNA_APP_ID") and os.getenv("ADZUNA_APP_KEY"):
        return "Adzuna"
    return "Ashby live"


@lru_cache(maxsize=1)
def snapshot():
    return json.loads((ROOT / "data/jobs.json").read_text(encoding="utf8"))


def download(url, **params):
    for attempt in range(2):
        try:
            response = httpx.get(url, params=params, timeout=12)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if attempt or (status != 429 and status < 500):
                raise ValueError(f"HTTP {status}") from None
            delay = exc.response.headers.get("Retry-After", "1")
            if not delay.isdigit() or int(delay) > 4:
                raise ValueError(f"HTTP {status}, retry deferred") from None
            time.sleep(int(delay))
        except httpx.HTTPError:
            if attempt:
                raise ValueError("connection failed or timed out") from None
            time.sleep(0.5)


def ashby(board, data=None):
    try:
        if data is None:
            data = download(
                "https://api.ashbyhq.com/posting-api/job-board/" + board.lower(), includeCompensation="true"
            )
        rows = data["jobs"]
        if not isinstance(rows, list):
            raise TypeError()
    except (ValueError, KeyError, TypeError) as e:
        return [], [f"{board} unavailable ({str(e)[:45] or 'invalid response'})."]
    jobs, skipped = [], 0
    for j in rows:
        try:
            if not j.get("isListed", True):
                continue
            parts = (j.get("compensation") or {}).get("summaryComponents") or []
            pay = next((s for s in parts if s.get("compensationType") == "Salary"), {})
            places = []
            for item in [j, *(j.get("secondaryLocations") or [])]:
                address = item.get("address") or {}
                address = address.get("postalAddress", address)
                fields = [
                    item.get("location"),
                    address.get("addressLocality"),
                    address.get("addressRegion"),
                    address.get("addressCountry"),
                ]
                places.append(
                    ", ".join(
                        dict.fromkeys(
                            part.strip() for x in fields if x for part in x.split(",") if part.strip()
                        )
                    )
                )
            jobs.append(
                Posting(
                    title=j["title"],
                    url=j["jobUrl"],
                    employer=board,
                    location=" | ".join(dict.fromkeys(places)),
                    published=j["publishedAt"][:10],
                    workplace=j.get("workplaceType") or "",
                    description=j.get("descriptionPlain") or "",
                    low=pay.get("minValue"),
                    high=pay.get("maxValue"),
                    currency=pay.get("currencyCode") or "",
                    period=pay.get("interval") or "",
                )
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            skipped += 1
    return jobs, [f"{board} had {skipped} invalid records."] if skipped else []


def adzuna(title, location, days):
    country = os.getenv("ADZUNA_COUNTRY", "us").lower()
    jobs, warnings = [], []
    if country not in CURRENCIES:
        return [], ["Unsupported Adzuna country. Check ADZUNA_COUNTRY."]
    try:
        data = download(
            f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",
            app_id=os.environ["ADZUNA_APP_ID"],
            app_key=os.environ["ADZUNA_APP_KEY"],
            what=title,
            where=location,
            max_days_old=days,
            results_per_page=50,
        )
        if not isinstance(data["results"], list):
            raise TypeError
        for j in data["results"]:
            try:
                disclosed = str(j.get("salary_is_predicted")) == "0"
                jobs.append(
                    Posting(
                        title=j["title"],
                        url=j["redirect_url"],
                        employer=j.get("company", {}).get("display_name") or "Unknown",
                        location=j["location"]["display_name"],
                        published=j["created"][:10],
                        description=j.get("description") or "",
                        low=j.get("salary_min") if disclosed else None,
                        high=j.get("salary_max") if disclosed else None,
                        currency=CURRENCIES[country],
                        period="1 YEAR",
                    )
                )
            except (KeyError, TypeError, ValueError, AttributeError):
                warnings.append("Skipped malformed Adzuna results.")
    except (KeyError, ValueError, TypeError) as exc:
        warnings.append(f"Adzuna unavailable ({str(exc)[:45] or 'invalid response'}).")
    return jobs, warnings


def words(value):
    return re.findall(r"[\w+#]+", value.casefold())


def in_location(query, locations):
    def tokens(text):
        return set(words(" ".join(PLACES.get(w, w) for w in words(text))))

    return any(tokens(query) <= tokens(place) for place in locations.split("|"))


def matches(j, titles, location, days, today, req, remote_search=False):
    try:
        age = (today - date.fromisoformat(j.published)).days
    except ValueError:
        return False
    if not 0 <= age < days:
        return False
    if not remote_search and not in_location(location, j.location):
        return False
    if req.workplace != "Any type":
        workplace = j.workplace or j.title + " " + j.description[:200]
        if req.workplace.lower().replace("-", "") not in workplace.lower().replace("-", ""):
            return False
    if req.seniority in LEVELS and not re.search(
        r"\b(" + LEVELS[req.seniority] + r")\b", j.title, re.IGNORECASE
    ):
        return False
    tokens = set(words(j.title))
    return any(words(t) and set(words(t)) <= tokens for t in titles)


def job_tool(req, as_of, approved, location, days):
    """Scope tool arguments to the current plan, including any approved edits."""

    @tool
    def search_jobs(titles: list[str]) -> dict:
        """Find postings for one or more exact title variants from this round's approved list."""
        if not titles or not set(titles) <= set(approved) or len(titles) > len(approved):
            raise ValueError("Unapproved titles")
        source = provider(req.mode)
        if source == "Ashby snapshot":
            groups = [([Posting.model_validate(j) for j in snapshot()["jobs"]], [])]
        elif source == "Adzuna":
            groups = [adzuna(t, location, days) for t in dict.fromkeys(titles)]
        else:
            with ThreadPoolExecutor(max_workers=4) as pool:
                groups = list(pool.map(ashby, BOARDS))
        found, notes = [], []
        for jobs, issues in groups:
            notes.extend(issues)
            for job in jobs:
                if matches(
                    job,
                    titles,
                    location,
                    days,
                    date.fromisoformat(as_of),
                    req,
                    remote_search=source == "Adzuna",
                ):
                    found.append(job)
        return {"jobs": found, "issues": notes}

    return search_jobs


def dedupe(jobs):
    seen, unique = set(), []
    for job in sorted(jobs, key=lambda j: j.published, reverse=True):
        url = str(job.url).split("?")[0].rstrip("/")
        key = tuple(" ".join(words(x)) for x in (job.employer, job.title, job.location))
        if url not in seen and key not in seen:
            unique.append(job)
            seen.update([url, key])
    return unique


if __name__ == "__main__":
    # Refresh the replay without redistributing full job descriptions.
    rows = []
    for board in BOARDS:
        jobs, warnings = ashby(board)
        if warnings:
            raise RuntimeError(warnings)
        for job in jobs:
            job.skills = keywords(job.description)
            rows.append(job.model_dump(mode="json", exclude={"description"}, exclude_defaults=True))
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data/jobs.json").write_text(
        json.dumps({"date": date.today().isoformat(), "jobs": rows}, ensure_ascii=False, indent=1),
        encoding="utf8",
    )
    print(len(rows), "records")
