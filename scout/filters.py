"""Conservative, explainable seniority and workplace classification."""

import re

LEVEL_PATTERNS = {
    "Executive": r"\b(chief \w+ officer|ceo|cto|cfo|coo|cmo|vice president|vp|c suite)\b",
    "Director": r"\b(director|head of)\b",
    "Lead": r"\b(lead|principal|staff)\b",
    "Senior": r"\b(senior|sr\.?|iii)\b",
    "Junior": r"\b(junior|jr\.?)\b",
    "Entry": r"\b(entry.level|graduate|intern|trainee|apprentice|early career)\b",
    "Mid": r"\b(mid.level|intermediate|ii)\b",
}


def seniority(job):
    for level, pattern in LEVEL_PATTERNS.items():
        if re.search(pattern, job.title, re.IGNORECASE):
            return level
    # Restrict description matching to statements about this role.
    for level, pattern in LEVEL_PATTERNS.items():
        if re.search(
            r"(?:this is (?:an? )?|seeking (?:an? )?|hiring (?:an? )?)" + pattern,
            job.description,
            re.IGNORECASE,
        ):
            return level
    experience = re.findall(
        r"\b(\d{1,2})\s*(?:\+|[-–]\s*\d{1,2})?\s*years?(?:\s+of)?\s+(?:professional |relevant |related |industry |work )?experience",
        job.description,
        re.IGNORECASE,
    )
    if experience:
        years = max(map(int, experience))
        return "Senior" if years >= 5 else "Mid" if years >= 2 else "Entry"
    return "Unknown"


def workplace(job):
    structured = job.workplace.casefold().replace("-", "").replace(" ", "")
    if structured in {"remote", "hybrid", "onsite"}:
        return {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}[structured]
    text = job.title + "\n" + job.description
    if re.search(r"\b(hybrid|\d+ days? (?:a |per )?week (?:in|at) (?:the )?office)\b", text, re.IGNORECASE):
        return "Hybrid"
    if re.search(
        r"\b(no remote|not remote|remote (?:work )?(?:is )?not (?:available|offered)|on.site|in.office|office.based)\b",
        text,
        re.IGNORECASE,
    ):
        return "On-site"
    if re.search(
        r"\b(fully remote|100% remote|remote (?:role|position|job|work)|work from home)\b",
        text,
        re.IGNORECASE,
    ):
        return "Remote"
    if re.search(r"\bremote\b", job.location + " " + job.title, re.IGNORECASE):
        return "Remote"
    return "Unknown"


def preference_match(job, request):
    """Unknown classifications are excluded when the user requests that filter."""
    if request.workplace != "Any type" and workplace(job) != request.workplace:
        return False
    level = seniority(job)
    if request.seniority == "Any level":
        return True
    if request.seniority == "Junior":
        return level in {"Junior", "Entry"}
    return level == request.seniority
