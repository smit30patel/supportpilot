"""OpenAI implementation of LLMClient."""

import json
import time
from collections.abc import Sequence
from typing import Any

import openai

from app.llm.base import (
    ChatMessage,
    LLMError,
    LLMRefusal,
    LLMResult,
    ToolCall,
    ToolSpec,
)
from app.llm.cost import estimate_cost


def _to_params(m: ChatMessage) -> list[dict[str, Any]]:
    if m.tool_results:
        return [
            {"role": "tool", "tool_call_id": r.call_id, "content": r.content}
            for r in m.tool_results
        ]
    if m.tool_calls:
        calls = [
            {
                "id": c.id,
                "type": "function",
                "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
            }
            for c in m.tool_calls
        ]
        return [{"role": "assistant", "content": m.content or None, "tool_calls": calls}]
    return [{"role": m.role, "content": m.content}]


class OpenAIClient:
    provider = "openai"

    def __init__(self, model: str, api_key: str, timeout_s: float = 60.0, max_retries: int = 3):
        if not api_key:
            raise LLMError("OPENAI_API_KEY is not set")
        self.model = model
        # The SDK retries connection errors, 408/409/429 and 5xx with exponential backoff.
        self._client = openai.OpenAI(api_key=api_key, timeout=timeout_s, max_retries=max_retries)

    def _call(
        self,
        system: str,
        messages: list[ChatMessage],
        max_tokens: int,
        response_format: Any = None,
        extra: dict[str, Any] | None = None,
    ):
        start = time.perf_counter()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_completion_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                *(p for m in messages for p in _to_params(m)),
            ],
            **(extra or {}),
        }
        if response_format is not None:
            kwargs["response_format"] = response_format
        try:
            response = self._client.chat.completions.create(**kwargs)
        except openai.OpenAIError as exc:
            raise LLMError(f"OpenAI call failed: {exc}") from exc
        latency_ms = int((time.perf_counter() - start) * 1000)

        choice = response.choices[0]
        if getattr(choice.message, "refusal", None):
            raise LLMRefusal("The model declined this request")
        if choice.finish_reason == "length":
            raise LLMError("The model hit max tokens before finishing")

        try:
            tool_calls = [
                ToolCall(c.id, c.function.name, json.loads(c.function.arguments))
                for c in getattr(choice.message, "tool_calls", None) or []
            ]
        except json.JSONDecodeError as exc:
            raise LLMError(f"Model returned invalid tool arguments: {exc}") from exc

        usage = response.usage
        in_tok = usage.prompt_tokens if usage else 0
        out_tok = usage.completion_tokens if usage else 0
        return LLMResult(
            provider=self.provider,
            model=self.model,
            text=choice.message.content or "",
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=latency_ms,
            cost_usd=estimate_cost(self.model, in_tok, out_tok),
            tool_calls=tool_calls,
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
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                        "strict": True,
                    },
                }
                for t in tools
            ]
            extra["tool_choice"] = "auto" if allow_tools else "none"
        return self._call(system, messages, max_tokens, extra=extra)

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
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": schema_name, "schema": schema, "strict": True},
        }
        result = self._call(system, [ChatMessage("user", prompt)], max_tokens, response_format)
        try:
            result.parsed = json.loads(result.text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Model returned invalid JSON: {exc}") from exc
        return result
