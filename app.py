import json
import logging
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import ValidationError

from scout.config import ConfigurationError, ModelError, live_configuration_issues, model_provider
from scout.graph import build_graph, language_model
from scout.jobs import ROOT, provider, snapshot, words
from scout.report import markdown
from scout.schema import Brief, Plan, Request

try:
    model = language_model()
except ConfigurationError:
    model = None
graph = build_graph(model)
try:
    CONFIGURED_PROVIDER = model_provider()
except ConfigurationError:
    CONFIGURED_PROVIDER = None
# Custom streaming reserves a worker for stream.wait; at least two are required.
MODEL_CONCURRENCY = 2 if CONFIGURED_PROVIDER == "groq" else 4
app = FastAPI(title="Talent Market Scout")
pending = {}
lock = Lock()


@app.get("/api/config")
def config():
    return {
        "live": provider("live"),
        "model": bool(model),
        "model_provider": CONFIGURED_PROVIDER,
        "model_mode": (getattr(model, "metadata", None) or {}).get("mode"),
        "issues": live_configuration_issues(),
        "date": snapshot()["date"],
        "count": len(snapshot()["jobs"]),
    }


@app.get("/api/examples/{name}")
def example(name: str):
    if name not in {"clear", "ambiguous"}:
        raise HTTPException(404)
    brief = Brief.model_validate_json((ROOT / "samples" / name / "brief.json").read_bytes())
    return {"brief": brief, "markdown": markdown(brief), "report_type": "sample"}


def advance(thread, command):
    config = {"configurable": {"thread_id": thread}, "max_concurrency": MODEL_CONCURRENCY}
    config["recursion_limit"] = 100
    try:
        result = graph.invoke(command, config)
    except (ConfigurationError, ModelError) as exc:
        raise HTTPException(503, str(exc)) from None
    except Exception as exc:  # noqa: BLE001 - sanitize errors at the HTTP boundary
        logging.getLogger(__name__).error("Graph execution failed (%s)", type(exc).__name__)
        raise HTTPException(
            503, "The run could not finish. Your checkpoint is preserved. Retry this step."
        ) from None
    if result.get("__interrupt__"):
        pause = result["__interrupt__"][0]
        with lock:
            pending[thread] = pause
        return {"thread": thread, "pause": pause.value, "token": pause.id}
    brief = result["brief"]
    graph.checkpointer.delete_thread(thread)
    return {"brief": brief, "markdown": markdown(brief), "report_type": "generated"}


@app.post("/api/runs")
def start(request: Request):
    return advance(uuid4().hex, {"original": request})


@app.get("/api/runs/{thread}/{token}")
def recover_pause(thread: str, token: str):
    with lock:
        pause = pending.get(thread)
        if not pause or pause.id != token:
            raise HTTPException(409, "This step has expired. Please start a new brief.")
        return {"thread": thread, "token": token, "pause": pause.value}


def prepare_resume(thread: str, token: str, answer: dict):
    with lock:
        pause = pending.get(thread)
        if not pause or token != pause.id:
            raise HTTPException(409, "This step has expired. Please start a new brief.")
        if pause.value["kind"] == "review":
            try:
                plan = Plan.model_validate(answer)
                if any(not words(t) or len(t) > 120 for t in plan.titles) or not words(plan.location):
                    raise ValueError
            except (ValidationError, ValueError):
                raise HTTPException(422, "Enter 1–5 titles, a location, 1–365 days and a target of 1–300.")
        else:
            if set(answer) != set(pause.value["questions"]) or any(
                not isinstance(v, str) or not 1 <= len(v.strip()) <= 100 for v in answer.values()
            ):
                raise HTTPException(422, "Please answer each question in 1–100 characters.")
        del pending[thread]
    checkpoint = graph.get_state({"configurable": {"thread_id": thread}})
    command = Command(resume=answer) if any(t.interrupts for t in checkpoint.tasks) else None
    return pause, command


@app.post("/api/runs/{thread}/{token}")
def resume(thread: str, token: str, answer: dict):
    pause, command = prepare_resume(thread, token, answer)
    try:
        return advance(thread, command)
    except HTTPException:
        with lock:
            pending[thread] = pause
        raise


def event_stream(thread, command, previous_pause=None):
    config = {"configurable": {"thread_id": thread}, "max_concurrency": MODEL_CONCURRENCY, "recursion_limit": 100}

    def line(event):
        return json.dumps(event, ensure_ascii=False) + "\n"

    try:
        for event in graph.stream(command, config, stream_mode="custom"):
            yield line({"type": "progress", **event})
        checkpoint = graph.get_state(config)
        interrupts = [i for t in checkpoint.tasks for i in t.interrupts]
        if interrupts:
            pause = interrupts[0]
            with lock:
                pending[thread] = pause
            reply = {"thread": thread, "pause": pause.value, "token": pause.id}
        else:
            brief = Brief.model_validate(checkpoint.values["brief"])
            reply = {
                "brief": brief.model_dump(mode="json"),
                "markdown": markdown(brief),
                "report_type": "generated",
            }
            graph.checkpointer.delete_thread(thread)
        yield line({"type": "result", "data": reply})
    except (ConfigurationError, ModelError) as exc:
        if previous_pause:
            with lock:
                pending[thread] = previous_pause
        yield line({"type": "error", "message": str(exc)})
    except Exception as exc:  # noqa: BLE001 - keep provider details out of HTTP output
        logging.getLogger(__name__).error("Stream failed (%s)", type(exc).__name__)
        if previous_pause:
            with lock:
                pending[thread] = previous_pause
        yield line({"type": "error", "message": "The run could not finish. Retry this step."})


@app.post("/api/stream/runs")
def start_stream(request: Request):
    return StreamingResponse(
        event_stream(uuid4().hex, {"original": request}),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/stream/runs/{thread}/{token}")
def resume_stream(thread: str, token: str, answer: dict):
    pause, command = prepare_resume(thread, token, answer)
    return StreamingResponse(
        event_stream(thread, command, pause),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
