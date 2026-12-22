"""A deterministic, offline LLMClient for tests, CI and running without an API key.

structured() returns an object that satisfies the schema's shape with empty values
(or whatever canned response was registered), so the rest of the pipeline can run.
"""

import json
from collections.abc import Sequence
from typing import Any

from app.llm.base import ChatMessage, LLMResult, ToolCall, ToolSpec


def _empty_for(schema: dict[str, Any]) -> Any:
    t = schema.get("type")
    if isinstance(t, list):  # e.g. ["string", "null"]
        return None if "null" in t else _empty_for({**schema, "type": t[0]})
    if "anyOf" in schema:
        return None
    if t == "object":
        return {k: _empty_for(v) for k, v in schema.get("properties", {}).items()}
    if t == "array":
        return []
    if t in ("number", "integer"):
        return 0
    if t == "boolean":
        return False
    if t == "string":
        return ""
    return None


class FakeClient:
    provider = "fake"

    def __init__(
        self,
        model: str = "fake-model",
        canned: dict[str, Any] | None = None,
        reply: str = "ok",
        script: Sequence[str | list[ToolCall]] = (),
    ):
        """script: what chat() does on each call in turn, a reply or tool calls. Then `reply`."""
        self.model = model
        self.canned = canned
        self.reply = reply
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    def _result(self, text: str, prompt: str) -> LLMResult:
        return LLMResult(
            provider=self.provider,
            model=self.model,
            text=text,
            input_tokens=len(prompt) // 4,
            output_tokens=len(text) // 4,
            latency_ms=0,
            cost_usd=0.0,
        )

    def chat(
        self,
        system: str,
        messages: list[ChatMessage],
        max_tokens: int = 4096,
        tools: Sequence[ToolSpec] = (),
        allow_tools: bool = True,
    ) -> LLMResult:
        self.calls.append({"system": system, "messages": messages, "allow_tools": allow_tools})
        step = self.script.pop(0) if self.script and allow_tools else self.reply
        sent = "".join(m.content for m in messages)
        if isinstance(step, str):
            return self._result(step, sent)
        result = self._result("", sent)
        result.tool_calls = step
        return result

    def complete(self, system: str, prompt: str, max_tokens: int = 4096) -> LLMResult:
        return self.chat(system, [ChatMessage("user", prompt)], max_tokens)

    def structured(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        schema_name: str = "result",
        max_tokens: int = 8192,
    ) -> LLMResult:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema})
        parsed = self.canned if self.canned is not None else _empty_for(schema)
        result = self._result(json.dumps(parsed), prompt)
        result.parsed = parsed
        return result
