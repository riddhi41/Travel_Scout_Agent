import math
import re
from collections import Counter
from datetime import UTC, date, datetime

from .schema import Brief, Evidence, Insight, Outlook, Pay, Recommendations, RunNotes

FACTORS = {"1 HOUR": 2080, "1 MONTH": 12, "1 WEEK": 52, "1 YEAR": 1}


def evidence(job, skills, currency, comparable=True):
    lo, hi = job.low, job.high
    salary, midpoint = None, None
    if any(x and math.isfinite(x) and x > 0 for x in (lo, hi)):
        salary = f"{job.currency} {lo or '?'}–{hi or '?'} / {job.period}"
        if (
            comparable
            and currency == job.currency
            and job.period in FACTORS
            and lo
            and hi
            and 0 < lo <= hi < 1e10
        ):
            midpoint = (lo + hi) * FACTORS[job.period] / 2
    return Evidence(
        **job.model_dump(
            include={"url", "title", "employer", "location", "published", "source", "source_id"}
        ),
        salary_currency=job.currency,
        original_low=lo,
        original_high=hi,
        original_period=job.period,
        annual_base_midpoint=(lo + hi) * FACTORS[job.period] / 2
        if comparable and job.period in FACTORS and lo and hi and 0 < lo <= hi < 1e10
        else None,
        salary=salary,
        annual_midpoint=midpoint,
        skills=skills,
    )


def percentile(values, p):
    if not values:
        return None
    pos = (len(values) - 1) * p
    a = int(pos)
    return round(values[a] + (values[math.ceil(pos)] - values[a]) * (pos - a))


def confidence(n, share, limited):
    if n >= 30 and share >= 0.6 and not limited:
        return "High"
    return "Medium" if n >= 10 and share >= 0.25 else "Low"


def counts(items):
    return dict(Counter(items).most_common(5))


def report(state):
    req, plan = state["request"], state["plan"]
    today = date.fromisoformat(state["as_of"])
    rows = sorted(state["evidence"], key=lambda x: (x.published, str(x.url)), reverse=True)
    n = len(rows)
    employers = [r.employer for r in rows if r.employer != "Unknown"]
    companies = counts(employers)

    def age(row):
        try:
            return (today - date.fromisoformat(row.published)).days
        except ValueError:
            return None

    recent = sum(age(r) is not None and 0 <= age(r) < 7 for r in rows)
    unknown_dates = sum(age(r) is None for r in rows)
    skills = counts(s for r in rows for s in sorted(set(r.skills)))
    with_skills = sum(bool(r.skills) for r in rows)
    disclosed = sum(r.salary is not None for r in rows)
    salaries = sorted(r.annual_midpoint for r in rows if r.annual_midpoint is not None)
    k = len(salaries)
    pay = Pay(
        currency=req.currency,
        disclosed=disclosed,
        disclosure_pct=round(100 * disclosed / n, 1) if n else None,
        comparable=k,
        p25=percentile(salaries, 0.25),
        median=percentile(salaries, 0.5),
        p75=percentile(salaries, 0.75),
    )
    pay_by_currency = {}
    for code in sorted({r.salary_currency for r in rows if r.salary_currency}):
        values = sorted(
            r.annual_base_midpoint
            for r in rows
            if r.salary_currency == code and r.annual_base_midpoint is not None
        )
        disclosed_currency = sum(r.salary is not None and r.salary_currency == code for r in rows)
        pay_by_currency[code] = Pay(
            currency=code,
            disclosed=disclosed_currency,
            disclosure_pct=round(100 * disclosed_currency / n, 1) if n else None,
            comparable=len(values),
            p25=percentile(values, 0.25),
            median=percentile(values, 0.5),
            p75=percentile(values, 0.75),
        )
    band = f"{req.currency} {pay.p25:,}–{pay.p75:,} per year" if k >= 3 else None
    notes = list(dict.fromkeys(state["issues"]))
    geo = plan.resolved_location
    if geo:
        notes.append(
            f"Requested location preserved as '{plan.location}'. Resolved geography is {geo.display_name} ({geo.source})."
        )
        if geo.note:
            notes.append(geo.note)
    notes.append("No nearby areas were added. Search broadening changes titles and dates only.")
    if len(pay_by_currency) > 1 or any(code != req.currency for code in pay_by_currency):
        notes.append(
            "No exchange-rate conversion was used. Additional currencies are reported separately, and the recommendation uses only the selected currency."
        )
    if unknown_dates:
        notes.append(
            f"{unknown_dates} postings have no usable published date. Date-window membership is unverified."
        )
    if any(not j.description for j in state["jobs"]) and state["request"].mode == "live":
        notes.append("Some descriptions are missing. Skill extraction is incomplete.")
    if n < len(state["jobs"]):
        notes.append(
            f"Model screening excluded {len(state['jobs']) - n} candidates after fetching. Search sufficiency was evaluated before screening."
        )
    limited = (
        bool(notes)
        or n < plan.target
        or len(set(employers)) < 3
        or max(companies.values(), default=0) > n / 2
    )
    if max(companies.values(), default=0) > n / 2:
        notes.append("One employer accounts for over half of the sample and may skew the findings.")
    if n < plan.target:
        notes.append(
            f"Below the target of {plan.target} after {len(state['searches'])} searches. Treat results as directional."
        )
    if not n:
        notes.append(
            "No matching evidence. Change the role or area, check the source, or widen the date range."
        )
    if not band:
        notes.append("Salary recommendation withheld. At least three comparable ranges are needed.")
    if state["source"] == "Adzuna":
        notes.append(
            "Adzuna country is selected from the resolved geography. Returned locations are filtered again. Annual salary fields are assumed, and predicted salaries are excluded."
        )
    else:
        notes.append(
            "Only seven Ashby boards are covered. Multi-location ranges may span several pay zones."
        )
    notes += [
        state["analysis_mode"],
        "Counts cover matching ads, not all vacancies or available candidates.",
        "Pay uses complete base ranges in the selected currency. Hourly × 2,080, weekly × 52, monthly × 12. No FX conversion.",
        "Skills are mentions, counted once per posting. Similar ads with the same employer, title and location are collapsed.",
    ]
    demand = f"{n} matching postings, {recent} published in the last 7 days."
    if companies:
        demand += (
            " Top employers include "
            + ", ".join(f"{a} ({b})" for a, b in list(companies.items())[:3])
            + "."
        )
    salary = (
        f"{disclosed} of {n} postings show pay ({pay.disclosure_pct}%)." if n else "No pay data available."
    )
    if k:
        salary += f" Median annual midpoint is {req.currency} {pay.median:,}. The middle 50% span {pay.p25:,}–{pay.p75:,}."
    elif n:
        salary += f" No complete, comparable {req.currency} ranges."
    skills_line = (
        "Most cited skills include " + ", ".join(f"{a} ({b})" for a, b in skills.items()) + "."
        if skills
        else "No supported skills identified."
    )
    findings = [
        Insight(
            dimension=d,
            finding=f,
            postings=m,
            confidence=confidence(m, m / max(n, 1), limited),
            evidence=[
                r
                for r in rows
                if d == "Demand"
                or (d == "Compensation" and r.annual_midpoint is not None)
                or (d == "Skills" and r.skills)
            ],
        )
        for d, f, m in [
            ("Demand", demand, n),
            ("Compensation", salary, k),
            ("Skills", skills_line, with_skills),
        ]
    ]
    if n >= 50 and recent >= 10 and len(companies) >= 4:
        outlook = Outlook(
            rating="Hard to fill",
            reason=f"{recent} new ads in a week point to strong competition across employers.",
        )
    elif n >= 10 and len(companies) >= 2:
        outlook = Outlook(
            rating="Competitive",
            reason=f"{n} ads across {len(set(employers))} employers suggest competing demand.",
        )
    elif n >= 5 and not state["issues"]:
        outlook = Outlook(
            rating="Favourable",
            reason="Few competing ads observed. Confirm local candidate supply before relying on this signal.",
        )
    else:
        outlook = Outlook(
            rating="Competitive",
            reason="Provisional planning assumption only. Evidence is too thin to assess competition.",
        )
    summary = f"The search found {n} matching postings for {req.role} in {plan.location} across {len(set(employers))} known employers. "
    summary += (
        f"{recent} appeared in the past week. " if n else "This does not establish a lack of demand. "
    )
    if band:
        summary += f"The middle half of comparable salary midpoints falls between {req.currency} {pay.p25:,} and {pay.p75:,} a year."
    elif n:
        summary += "There is too little comparable pay data to suggest a salary band."
    title = plan.titles[0]
    if rows:
        title = max(plan.titles, key=lambda t: sum(t.casefold() in r.title.casefold() for r in rows))
    if req.seniority != "Any level" and req.seniority.lower() not in title.lower():
        title = req.seniority + " " + title
    return Brief(
        role=req.role,
        location=plan.location,
        summary=summary.strip(),
        insights=findings,
        employers=companies,
        posted_last_7_days=recent,
        pay=pay,
        pay_by_currency=pay_by_currency,
        skills=skills,
        recommendations=Recommendations(title=title, salary_band=band, skills=list(skills)[:3]),
        outlook=outlook,
        run_notes=RunNotes(
            original=state["original"],
            questions=state["answers"],
            plan=plan,
            searches=state["searches"],
            source=state["source"],
            as_of=state["as_of"],
            analysed=n,
            assumptions=notes,
            retrieved=state.get("retrieved", len(state["jobs"])),
            unique=len(state["jobs"]),
            retries=max(0, len(state["searches"]) - 1),
            resolved=req,
            limitations=notes,
            resolved_location=geo,
            generated_at=datetime.now(UTC).isoformat(),
        ),
        evidence=rows,
    )


def markdown(brief):
    def clean(value):
        return re.sub(r"([\\\[\]<>*_~\x60])", r"\\\1", str(value).replace("\n", " "))

    rec, log = brief.recommendations, brief.run_notes
    lines = [
        f"# {clean(brief.role)} · {clean(brief.location)}",
        "",
        f"{log.as_of} · {log.source} · {log.analysed} postings",
        "",
        clean(brief.summary),
        "",
        "## Market insights",
        "",
    ]
    for i in brief.insights:
        lines += [
            f"**{i.dimension}** · {i.confidence} confidence · n={i.postings}",
            "",
            clean(i.finding),
            "",
        ]
        links = [f"[{clean(r.employer)}]({r.url})" for r in i.evidence if r.url]
        if links:
            lines += ["Supporting postings — " + ", ".join(links), ""]
    if brief.pay_by_currency:
        lines += [
            "## Pay by currency",
            "",
            "All amounts below are annual range midpoints. No currency conversion.",
            "",
        ]
        for code, pay in brief.pay_by_currency.items():
            values = (
                f"median {pay.median:,}, middle 50% {pay.p25:,}–{pay.p75:,}"
                if pay.median is not None
                else "no comparable complete ranges"
            )
            lines.append(f"- {code} — {values} · {pay.comparable} comparable postings")
        lines.append("")
    lines += [
        "## Recommendations",
        "",
        f"- Advertise as **{clean(rec.title)}**",
        "- Salary band — " + (rec.salary_band or "Insufficient evidence"),
        "- Lead with " + (clean(", ".join(rec.skills)) or "skills confirmed by the hiring manager"),
        "",
        "## Hiring outlook",
        "",
        f"**{brief.outlook.rating}** — {brief.outlook.reason}",
        "",
        "## Run notes",
        "",
        f"- Request — {clean(log.original.role)}, {clean(log.original.location)}",
        f"- Filters — {log.original.seniority}, {log.original.workplace}, {log.original.currency}",
    ]
    lines += [
        f"- Retrieved matching rows (including repeats) — {log.retrieved}",
        f"- Unique candidates before screening — {log.unique}",
        f"- Unique postings analysed — {log.analysed}",
        f"- Additional search attempts — {log.retries}",
    ]
    if not log.questions:
        lines.append("- No clarification needed.")
    for item in log.questions:
        lines.append(f"- {clean(item['question'])} **{clean(item['answer'])}**")
    for s in log.searches:
        lines.append(
            f"- {clean(', '.join(s['titles']))} · {s['days']} days · {s['total']} distinct matches so far"
        )
    lines += ["- " + clean(note) for note in log.assumptions]
    lines += ["", "## Posting evidence", ""]
    for r in brief.evidence:
        lines.append(
            f"- {(f'[{clean(r.title)}]({r.url})' if r.url else clean(r.title))} · {clean(r.employer)} · {r.published} · "
            f"{clean(r.salary or 'Pay unavailable')} · {clean(', '.join(r.skills) or 'No skills extracted')}"
        )
    return "\n".join(lines) + "\n"
