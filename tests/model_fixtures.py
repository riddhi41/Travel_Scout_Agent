"""Offline graph fixture only. Never used for live integration verification."""

import json
from types import SimpleNamespace


class FixtureModel:
    """Keep geography/pay unit tests independent of an external model server."""

    def bind_tools(self, tools, **kwargs):
        def invoke(messages):
            payload = json.loads(messages[1][1])
            return SimpleNamespace(tool_calls=[{
                "name": tools[0].name,
                "args": {"titles": [payload["approved"][0]], "target_location": payload["target_location"]},
            }])
        return SimpleNamespace(invoke=invoke)

    def with_structured_output(self, schema, **kwargs):
        def invoke(messages):
            if schema.__name__ == "SearchAdvice":
                return schema(role_question=None, location_question=None, alternate_titles=[])
            rows = json.loads(messages[1][1])["postings"]
            return schema(readings=[{
                "index": row["index"], "relevant": True, "comparable_base_pay": True,
                "skills": [skill for skill in ("SQL", "PostgreSQL", "Python") if skill in row["description"]],
            } for row in rows])
        return SimpleNamespace(invoke=invoke)
