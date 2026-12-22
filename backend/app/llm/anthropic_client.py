"""Anthropic (Claude) implementation of LLMClient."""

import json
import time
from collections.abc import Sequence
from typing import Any

import anthropic
from anthropic.types import OutputConfigParam

from app.llm.base import (
    ChatMessage,
    LLMError,
    LLMRefusal,
    LLMResult,
    ToolCall,
    ToolSpec,
)
from app.llm.cost import estimate_cost


def _to_param(m: ChatMessage) -> dict[str, Any]:
    if m.raw is not None:  # includes thinking blocks, which must go back exactly as they came
        return {"role": m.role, "content": m.raw}
    if m.tool_results:
        return {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": r.call_id,
                    "content": r.content,
                    "is_error": r.is_error,
                }
                for r in m.tool_results
            ],
        }
    if m.tool_calls:
        text = [{"type": "text", "text": m.content}] if m.content else []
        calls = [
            {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
            for c in m.tool_calls
        ]
        return {"role": "assistant", "content": [*text, *calls]}
    return {"role": m.role, "content": m.content}


class AnthropicClient:
    provider = "anthropic"

    def __init__(self, model: str, api_key: str, timeout_s: float = 60.0, max_retries: int = 3):
        if not api_key:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        self.model = model
        # The SDK retries connection errors, 408/409/429 and 5xx with exponential backoff.
        self._client = anthropic.Anthropic(
            api_key=api_key, timeout=timeout_s, max_retries=max_retries
        )

    def _call(
        self,
        system: str,
        messages: list[ChatMessage],
        max_tokens: int,
        output_config: OutputConfigParam,
        extra: dict[str, Any] | None = None,
    ) -> LLMResult:
        params: list[Any] = [_to_param(m) for m in messages]
        start = time.perf_counter()
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=params,
                output_config=output_config,
                **(extra or {}),
            )
        except anthropic.APIError as exc:  # covers status, connection and timeout errors
            raise LLMError(f"Anthropic call failed: {exc}") from exc
        latency_ms = int((time.perf_counter() - start) * 1000)

        if response.stop_reason == "refusal":
            raise LLMRefusal("The model declined this request")
        if response.stop_reason == "max_tokens":
            raise LLMError("The model hit max_tokens before finishing")

        if response.stop_reason not in ("end_turn", "tool_use"):
            raise LLMError(f"Unexpected stop reason: {response.stop_reason}")

        tool_calls = [
            ToolCall(b.id, b.name, dict(b.input)) for b in response.content if b.type == "tool_use"
        ]
        text = "".join(b.text for b in response.content if b.type == "text")
        usage = response.usage
        return LLMResult(
            provider=self.provider,
            model=self.model,
            text=text,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            latency_ms=latency_ms,
            cost_usd=estimate_cost(self.model, usage.input_tokens, usage.output_tokens),
            tool_calls=tool_calls,
            raw=response.content,
        )

    def chat(
        self,
        system: str,
        messages: list[ChatMessage],
        max_tokens: int = 4096,
        tools: Sequence[ToolSpec] = (),
        allow_tools: bool = True,
    ) -> LLMResult:
        extra: dict[str, Any] = {}
        if tools:
            extra["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.parameters,
                    "strict": True,  # the API guarantees arguments that match the schema
                }
                for t in tools
            ]
            extra["tool_choice"] = {"type": "auto" if allow_tools else "none"}
        # "low" made more reasoning slips in the evals, at the same cost and speed.
        return self._call(system, messages, max_tokens, {"effort": "medium"}, extra)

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
        # Structured outputs: the API constrains the reply to valid JSON for this schema.
        result = self._call(
            system,
            [ChatMessage("user", prompt)],
            max_tokens,
            {"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        )
        try:
            result.parsed = json.loads(result.text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Model returned invalid JSON: {exc}") from exc
        return result
