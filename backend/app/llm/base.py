"""The provider-agnostic LLM interface.

Every provider client implements three methods:
  chat(system, messages, tools)         -> free text or tool calls, given the conversation
  complete(system, prompt)              -> free text, for a single message
  structured(system, prompt, schema)    -> a dict that matches the JSON Schema

All return an LLMResult that carries token counts, cost and latency, so the
caller can log every call the same way no matter which provider ran it.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable


class LLMError(Exception):
    """Any provider failure the caller should treat as 'this reply failed'."""

    def __init__(self, message: str, calls: "list[LLMResult] | None" = None):
        super().__init__(message)
        self.calls = calls or []  # paid calls made before the failure (for cost logging)


class LLMRefusal(LLMError):
    """The model declined the request."""


@dataclass(frozen=True)
class ToolSpec:
    """A tool the model may call. parameters is a JSON Schema."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class ChatMessage:
    """One message. An assistant message may carry tool calls, and the user message right after it
    then carries their results."""

    role: Literal["user", "assistant"]
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_results: tuple[ToolResult, ...] = ()
    raw: Any = None  # the provider's own reply, which some must get back unchanged


@dataclass
class LLMResult:
    provider: str
    model: str
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cost_usd: float
    parsed: dict[str, Any] | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None


@runtime_checkable
class LLMClient(Protocol):
    provider: str
    model: str

    def chat(
        self,
        system: str,
        messages: list[ChatMessage],
        max_tokens: int = 4096,
        tools: Sequence[ToolSpec] = (),
        allow_tools: bool = True,  # False: the tools stay visible, but the model must answer
    ) -> LLMResult: ...

    def complete(self, system: str, prompt: str, max_tokens: int = 4096) -> LLMResult: ...

    def structured(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        schema_name: str = "result",
        max_tokens: int = 8192,
    ) -> LLMResult: ...
