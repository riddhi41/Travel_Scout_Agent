"""Run both examples through the same graph as the web server."""

from langgraph.types import Command

from .graph import build_graph
from .jobs import ROOT
from .report import markdown
from .schema import Request


def generate():
    graph = build_graph()
    for name, role, place in [
        ("clear", "Product Manager", "San Francisco"),
        ("ambiguous", "Engineer", "New York"),
    ]:
        config = {"configurable": {"thread_id": name}}
        state = graph.invoke({"original": Request(role=role, location=place)}, config)
        if name == "ambiguous":
            assert "role" in state["__interrupt__"][0].value["questions"]
            state = graph.invoke(Command(resume={"role": "Software Engineer"}), config)
        brief = state["brief"]
        print(brief.summary, brief.skills, brief.employers)
        folder = ROOT / "samples" / name
        folder.mkdir(exist_ok=True, parents=True)
        (folder / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf8")
        (folder / "brief.md").write_text(markdown(brief), encoding="utf8")


if __name__ == "__main__":
    generate()
