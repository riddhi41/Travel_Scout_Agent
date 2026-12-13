"""Public Ashby boards, a compact replay, and optional Adzuna search."""

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from langchain.tools import tool

from .config import ROOT, ConfigurationError, failure_category, require_credentials
from .filters import preference_match, seniority, workplace
from .geography import location_matches, resolve
from .schema import Posting
from .skills import keywords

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
    "at": "EUR",
    "be": "EUR",
    "br": "BRL",
    "ch": "CHF",
    "es": "EUR",
    "it": "EUR",
    "mx": "MXN",
    "pl": "PLN",
    "za": "ZAR",
}


def provider(mode):
    if mode == "snapshot":
        return "Ashby snapshot"
    if any(os.getenv(name, "").strip() for name in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")):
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
                raise ValueError(failure_category(exc)) from None
            delay = exc.response.headers.get("Retry-After", "1")
            if not delay.isdigit() or int(delay) > 4:
                raise ValueError(f"{failure_category(exc)}, retry deferred") from None
            time.sleep(int(delay))
        except httpx.HTTPError as exc:
            if attempt:
                raise ValueError(failure_category(exc)) from None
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
                    source="Ashby",
                    source_id=str(j.get("id") or ""),
                    title=j["title"],
                    url=j.get("jobUrl") or j.get("applyUrl") or None,
                    employer=board,
                    location=" | ".join(dict.fromkeys(places)),
                    published=(j.get("publishedAt") or "")[:10],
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


def adzuna(title, location, days, country=None):
    try:
        app_id, app_key = require_credentials("ADZUNA_APP_ID", "ADZUNA_APP_KEY")
    except ConfigurationError as exc:
        return [], [f"Adzuna unavailable. {exc}"]
    country = (country or resolve(location)[0].country_code).lower()
    if not country:
        return [], ["Could not determine an Adzuna country for this location."]
    jobs, warnings = [], []
    if country not in CURRENCIES:
        return [], ["Unsupported Adzuna country for the requested location."]
    try:
        data = download(
            f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",
            app_id=app_id,
            app_key=app_key,
            what=title,
            where=location,
            max_days_old=days,
            results_per_page=50,
            # Adzuna rejects zero. Geographic matching below still enforces the requested place.
            distance=1,
            **{"content-type": "application/json"},
        )
        if not isinstance(data["results"], list):
            raise TypeError
        for j in data["results"]:
            try:
                disclosed = str(j.get("salary_is_predicted")) == "0"
                jobs.append(
                    Posting(
                        source="Adzuna",
                        source_id=str(j.get("id") or ""),
                        title=j["title"],
                        url=j.get("redirect_url") or None,
                        employer=(j.get("company") or {}).get("display_name") or "Unknown",
                        location=j["location"]["display_name"],
                        published=(j.get("created") or "")[:10],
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
    place, question = resolve(query)
    return question is None and location_matches(place, locations)


def matches(j, titles, location, days, today, req, remote_search=False):
    try:
        age = (today - date.fromisoformat(j.published)).days
    except ValueError:
        age = None
    if age is not None and not 0 <= age < days:
        return False
    place, question = resolve(location)
    if question or not location_matches(place, j.location, workplace(j)):
        return False
    if place.remote_only and workplace(j) != "Remote":
        return False
    if not preference_match(j, req):
        return False
    tokens = set(words(j.title))
    return any(words(t) and set(words(t)) <= tokens for t in titles)


def job_tool(req, as_of, approved, location, days):
    """Scope tool arguments to the current plan, including any approved edits."""

    place, problem = resolve(location)

    @tool
    def search_jobs(titles: list[str], target_location: str = location) -> dict:
        """Find postings for one or more exact title variants from this round's approved list."""
        if not titles or not set(titles) <= set(approved) or len(titles) > len(approved):
            raise ValueError("Unapproved titles")
        if target_location != location:
            raise ValueError("The approved location must be preserved.")
        if problem:
            return {"jobs": [], "issues": [problem]}
        source = provider(req.mode)
        if source == "Ashby snapshot":
            saved, warnings = [], []
            for row in snapshot()["jobs"]:
                try:
                    saved.append(Posting.model_validate({"source": "Ashby snapshot", **row}))
                except (TypeError, ValueError):
                    warnings.append("Skipped invalid snapshot records.")
            groups = [(saved, warnings)]
        elif source == "Adzuna":
            if place.country_code.lower() not in CURRENCIES:
                return {
                    "jobs": [],
                    "issues": [
                        f"Adzuna cannot search {place.display_name} as a single supported country market. Choose a supported country."
                    ],
                }
            query_location = (
                place.name
                if place.kind in {"country", "region"}
                else ", ".join(x for x in [place.name, place.region] if x)
            )
            groups = [adzuna(t, query_location, days, place.country_code) for t in dict.fromkeys(titles)]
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
        scanned = [job for rows, _ in groups for job in rows]
        if req.seniority != "Any level":
            unknown = sum(seniority(job) == "Unknown" for job in scanned)
            notes.append(
                f"Seniority is classified from explicit role wording or experience requirements. {unknown} source rows had unknown seniority and were excluded."
            )
        if req.workplace != "Any type" or place.remote_only:
            unknown = sum(workplace(job) == "Unknown" for job in scanned)
            notes.append(
                f"Workplace is classified from structured fields or explicit posting text. {unknown} source rows had unknown workplace and were excluded when filtering."
            )
        if source != "Adzuna":
            notes.append(
                "Coverage is limited to seven employer boards. An empty result does not mean this market has no jobs. Configure Adzuna for broader occupational coverage."
            )
        return {"jobs": found, "issues": notes}

    return search_jobs


def dedupe(jobs):
    seen, unique = set(), []
    for job in sorted(jobs, key=lambda j: j.published, reverse=True):
        identities = []
        if job.url:
            u = urlsplit(job.url)
            query = urlencode(
                sorted(
                    (k, v)
                    for k, v in parse_qsl(u.query)
                    if not k.lower().startswith("utm_") and k.lower() not in {"ref", "source"}
                )
            )
            identities.append(
                ("url", urlunsplit((u.scheme, u.netloc.lower(), u.path.rstrip("/"), query, "")))
            )
        if job.source_id:
            identities.append(("id", job.source, job.source_id))
        # Fallback also collapses syndicated copies without a stable shared ID.
        identities.append(
            ("fields", *(" ".join(words(x)) for x in (job.employer, job.title, job.location)))
        )
        if not any(key in seen for key in identities):
            unique.append(job)
        seen.update(identities)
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
