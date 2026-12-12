from threading import Lock
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import ValidationError

from scout.graph import build_graph, language_model
from scout.jobs import ROOT, provider, snapshot, words
from scout.report import markdown
from scout.schema import Brief, Plan, Request

load_dotenv(ROOT / ".env")
model = language_model()
graph = build_graph(model)
app = FastAPI(title="Talent Market Scout")
pending = {}
lock = Lock()


@app.get("/api/config")
def config():
    return {
        "live": provider("live"),
        "model": bool(model),
        "date": snapshot()["date"],
        "count": len(snapshot()["jobs"]),
    }


@app.get("/api/examples/{name}")
def example(name: str):
    if name not in {"clear", "ambiguous"}:
        raise HTTPException(404)
    brief = Brief.model_validate_json((ROOT / "samples" / name / "brief.json").read_bytes())
    return {"brief": brief, "markdown": markdown(brief)}


def advance(thread, command):
    config = {"configurable": {"thread_id": thread}, "max_concurrency": 4}
    result = graph.invoke(command, config)
    if result.get("__interrupt__"):
        pause = result["__interrupt__"][0]
        with lock:
            pending[thread] = pause
        return {"thread": thread, "pause": pause.value, "token": pause.id}
    brief = result["brief"]
    graph.checkpointer.delete_thread(thread)
    return {"brief": brief, "markdown": markdown(brief)}


@app.post("/api/runs")
def start(request: Request):
    return advance(uuid4().hex, {"original": request})


@app.post("/api/runs/{thread}/{token}")
def resume(thread: str, token: str, answer: dict):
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
    return advance(thread, Command(resume=answer))


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
