"""Exercise the real ChatOpenAI adapter against a local scripted HTTP transport."""

import json

import httpx
from langchain_openai import ChatOpenAI

from scout import graph, jobs
from scout.schema import Posting, Request


def test_chat_completions_contract(monkeypatch):
    history = []

    def respond(request):
        payload = json.loads(request.content)
        if "tools" in payload:
            name = payload["tools"][0]["function"]["name"]
            assert name == "search_jobs"
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "type": "function",
                        "id": "call_test",
                        "function": {
                            "name": name,
                            "arguments": json.dumps({"titles": ["Software Engineer"]}),
                        },
                    }
                ],
            }
        else:
            name = payload["response_format"]["json_schema"]["name"]
            assert payload["response_format"]["json_schema"]["strict"]
            if name == "SearchAdvice":
                value = {"role_question": None, "location_question": None, "alternate_titles": []}
            else:
                assert name == "Batch"
                assert "SQL" in payload["messages"][-1]["content"]
                value = {
                    "readings": [
                        {
                            "index": 0,
                            "relevant": True,
                            "comparable_base_pay": True,
                            "skills": ["SQL", "Fabricated"],
                        }
                    ]
                }
            message = {"role": "assistant", "content": json.dumps(value)}
        history.append(name)
        return httpx.Response(
            200,
            json={
                "id": "test",
                "model": "gpt-4.1-mini",
                "created": 1,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": "tool_calls" if "tools" in payload else "stop",
                    }
                ],
            },
        )

    job = Posting(
        url="https://example.org/1",
        title="Software Engineer",
        description="SQL",
        location="Bengaluru",
        employer="Fixture",
        published=jobs.date.today().isoformat(),
    )
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    monkeypatch.setattr(jobs, "BOARDS", ["Fixture"])
    monkeypatch.setattr(jobs, "ashby", lambda board: ([job], []))
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        model = ChatOpenAI(model="gpt-4.1-mini", api_key="test-only", http_client=client, max_retries=0)
        req = Request(role="Software Engineer", location="Bangalore", mode="live")
        result = graph.build_graph(model).invoke({"original": req}, {"configurable": {"thread_id": "test"}})
    assert history == ["SearchAdvice", "search_jobs", "search_jobs", "search_jobs", "Batch"]
    assert result["brief"].skills == {"SQL": 1}
    assert not result["issues"]
