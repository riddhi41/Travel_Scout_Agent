"""Opt-in live checks: python -m scout.verify_integrations. Never print raw errors."""

import argparse
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from dotenv import dotenv_values

from .config import ROOT, credential, failure_category, model_failure, model_name, model_provider, model_key_name
from .graph import Batch, SearchAdvice, language_model
from .llm import structured_model
from .jobs import BOARDS, adzuna, ashby, job_tool
from .schema import Request


def check_model():
    try:
        selected_model = model_name()
        model = language_model()
        advice = structured_model(model, SearchAdvice).invoke(
            [
                ("system", "Return null questions and an empty alternate_titles list. Return only JSON matching the response schema; do not call tools."),
                ("human", "Software Engineer in London, UK."),
            ]
        )
        SearchAdvice.model_validate(advice)
    except Exception as exc:
        return {"status": "failed", "reason": model_failure(exc)}

    result = {"status": "verified", "mode": "cloud", "model": selected_model, "structured_output": "successful API response"}
    try:
        req = Request(role="Software Engineer", location="London", mode="live")
        tool = job_tool(req, datetime.now(timezone.utc).date().isoformat(), [req.role], req.location, 30)
        response = model.bind_tools([tool]).invoke(
            "Call search_jobs with titles ['Software Engineer'] and target_location 'London'."
        )
        if not any(
            c["name"] == "search_jobs"
            and c["args"].get("titles") == [req.role]
            and c["args"].get("target_location") == req.location
            for c in response.tool_calls
        ):
            result["status"] = "partial"
            result["tool_calling"] = "failed: invalid response"
        else:
            result["tool_calling"] = "successful API response"
    except Exception as exc:
        result["status"] = "partial"
        result["tool_calling"] = "failed: " + model_failure(exc)
    try:
        batch = structured_model(model, Batch).invoke([
            ("system", "Extract one reading for posting index 0. It is relevant Software Engineer base pay. Extract exactly the explicit skills Python and SQL. Return only JSON matching the response schema; do not call tools."),
            ("human", "Index 0: Software Engineer. Required skills: Python and SQL. Base salary GBP 60000 to 80000 per year."),
        ])
        batch = Batch.model_validate(batch)
        if len(batch.readings) != 1 or batch.readings[0].index != 0 or set(batch.readings[0].skills) != {"Python", "SQL"}:
            result["status"] = "partial"
            result["batch_analysis"] = "failed: invalid response"
        else:
            result["batch_analysis"] = "successful API response"
    except Exception as exc:
        result["status"] = "partial"
        result["batch_analysis"] = "failed: " + model_failure(exc)
    return result


def check_jobs(fetch, *args):
    try:
        rows, issues = fetch(*args)
        if issues:
            # Adapter errors contain only controlled text; do not echo arbitrary responses.
            text = " ".join(issues)
            reasons = [
                "Missing credentials", "authentication rejected", "permission denied", "rate limited",
                "upstream server error", "request timed out", "network connection failed",
                "invalid request", "resource or model not found",
            ]
            reason = next((r.lower() for r in reasons if r in text), "invalid or incomplete response")
            return {"status": "failed", "reason": reason, "postings": len(rows)}
        return {"status": "verified", "postings": len(rows), "response": "successful API response"}
    except Exception as exc:
        return {"status": "failed", "reason": failure_category(exc)}


def main():
    # Suppress SDK diagnostics even when debug logging is enabled externally.
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description="Make real requests and report safe statuses.")
    parser.add_argument("--model-only", action="store_true", help="Check only the selected model provider.")
    args = parser.parse_args()
    selected = model_provider()
    if args.model_only:
        result = check_model()
        print(json.dumps({selected: result}, indent=2))
        return 0 if result["status"] == "verified" else 1
    names = (model_key_name(), "ADZUNA_APP_ID", "ADZUNA_APP_KEY")
    file_values = dotenv_values(ROOT / ".env")
    report = {
        "tested_at": datetime.now(timezone(timedelta(hours=5, minutes=30))).isoformat(timespec="seconds"),
        "credentials": {
            name: {
                "configured": bool(credential(name)),
                "matches_root_dotenv": bool(credential(name)) and credential(name) == file_values.get(name),
            }
            for name in names
        },
        selected: check_model(),
        "adzuna": check_jobs(adzuna, "Software Engineer", "London", 30, "gb"),
    }
    with ThreadPoolExecutor(max_workers=4) as pool:
        report["ashby"] = dict(zip(BOARDS, pool.map(lambda b: check_jobs(ashby, b), BOARDS)))
    print(json.dumps(report, indent=2))
    checks = [report[selected], report["adzuna"], *report["ashby"].values()]
    return 0 if all(r["status"] == "verified" for r in checks) else 1


if __name__ == "__main__":
    try:
        exit_code = main()
    except Exception as exc:
        print(json.dumps({"status": "failed", "reason": failure_category(exc)}))
        exit_code = 1
    raise SystemExit(exit_code)
