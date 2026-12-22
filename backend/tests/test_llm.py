from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.llm.anthropic_client import AnthropicClient
from app.llm.base import (
    ChatMessage,
    LLMClient,
    LLMError,
    LLMRefusal,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from app.llm.cost import estimate_cost, log_call, spend_last_24h
from app.llm.factory import get_llm_client
from app.llm.fake_client import FakeClient
from app.llm.openai_client import OpenAIClient
from app.models import LLMCall

SCHEMA = {
    "type": "object",
    "properties": {
        "vendor_name": {"type": "string"},
        "total": {"type": "number"},
        "line_items": {"type": "array", "items": {"type": "object"}},
        "due_date": {"type": ["string", "null"]},
    },
    "required": ["vendor_name", "total", "line_items", "due_date"],
    "additionalProperties": False,
}


def test_estimate_cost_known_model():
    # 1M in + 1M out on Haiku 5.5 = $0.10 + $0.50
    assert estimate_cost("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.60)


def test_estimate_cost_unknown_model_is_zero():
    assert estimate_cost("some-new-model", 1000, 1000) == 0.0


def test_factory_picks_provider_and_default_model():
    fake = get_llm_client(Settings(llm_provider="fake"))
    assert isinstance(fake, FakeClient)
    assert isinstance(fake, LLMClient)

    a = get_llm_client(Settings(llm_provider="anthropic", anthropic_api_key="test"))
    assert isinstance(a, AnthropicClient) and a.model == "claude-haiku-5-5"

    o = get_llm_client(Settings(llm_provider="openai", openai_api_key="test", llm_model="x"))
    assert isinstance(o, OpenAIClient) and o.model == "x"


def test_factory_errors():
    with pytest.raises(LLMError):
        get_llm_client(Settings(llm_provider="nope"))
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        get_llm_client(Settings(llm_provider="anthropic", anthropic_api_key=""))


def test_fake_structured_matches_schema_shape():
    result = FakeClient().structured("sys", "doc text", SCHEMA)
    assert result.parsed == {"vendor_name": "", "total": 0, "line_items": [], "due_date": None}


def _fake_anthropic_response(text: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
    )


def test_anthropic_structured_parses_and_costs(monkeypatch):
    client = AnthropicClient("claude-haiku-5-5", api_key="test")
    sent = {}

    def fake_create(**kwargs):
        sent.update(kwargs)
        return _fake_anthropic_response('{"vendor_name": "Acme", "total": 12.5}')

    monkeypatch.setattr(client._client.messages, "create", fake_create)
    result = client.structured("sys", "doc", SCHEMA)

    assert result.parsed == {"vendor_name": "Acme", "total": 12.5}
    assert sent["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert result.cost_usd == pytest.approx(estimate_cost("claude-haiku-5-5", 1000, 200))


def test_anthropic_refusal_raises(monkeypatch):
    client = AnthropicClient("claude-haiku-5-5", api_key="test")
    monkeypatch.setattr(
        client._client.messages, "create", lambda **_: _fake_anthropic_response("", "refusal")
    )
    with pytest.raises(LLMRefusal):
        client.structured("sys", "doc", SCHEMA)


def test_openai_structured_parses(monkeypatch):
    client = OpenAIClient("gpt-6-luna", api_key="test")
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content='{"total": 3}', refusal=None),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(prompt_tokens=500, completion_tokens=50),
    )
    sent = {}

    def fake_create(**kwargs):
        sent.update(kwargs)
        return response

    monkeypatch.setattr(client._client.chat.completions, "create", fake_create)
    result = client.structured("sys", "doc", SCHEMA, schema_name="invoice")
    assert result.parsed == {"total": 3}
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert result.input_tokens == 500


def test_log_call_and_daily_spend(db):
    result = FakeClient().complete("sys", "hello")
    result.cost_usd = 0.25
    log_call(db, result)
    old = LLMCall(
        provider="x", model="y", cost_usd=5.0, created_at=datetime.now(UTC) - timedelta(days=2)
    )
    db.add(old)
    db.commit()

    assert db.query(LLMCall).count() == 2
    assert spend_last_24h(db) == pytest.approx(0.25)


# ---- Tools

TOOL = ToolSpec("get_order", "Get an order", {"type": "object", "properties": {}})
CONVERSATION = [
    ChatMessage("user", "hi"),
    ChatMessage("assistant", "", (ToolCall("t1", "get_order", {"id": 1}),), raw=["raw blocks"]),
    ChatMessage("user", tool_results=(ToolResult("t1", "{}", is_error=True),)),
]


def test_anthropic_tool_round_trip(monkeypatch):
    client = AnthropicClient("claude-haiku-5-5", api_key="test")
    blocks = [
        SimpleNamespace(type="thinking", thinking="", signature="s"),
        SimpleNamespace(type="tool_use", id="t2", name="get_order", input={"id": 2}),
    ]
    sent = {}

    def fake_create(**kwargs):
        sent.update(kwargs)
        usage = SimpleNamespace(input_tokens=1, output_tokens=1)
        return SimpleNamespace(content=blocks, stop_reason="tool_use", usage=usage)

    monkeypatch.setattr(client._client.messages, "create", fake_create)
    result = client.chat("sys", CONVERSATION, tools=[TOOL], allow_tools=False)

    assert result.tool_calls == [ToolCall("t2", "get_order", {"id": 2})]
    assert result.raw is blocks  # thinking blocks included, to be sent back unchanged
    assert sent["tool_choice"] == {"type": "none"}
    assert sent["tools"][0]["strict"] is True
    assert sent["messages"][1] == {"role": "assistant", "content": ["raw blocks"]}
    assert sent["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "t1", "content": "{}", "is_error": True}
    ]


def test_anthropic_unexpected_stop_reason_is_an_error(monkeypatch):
    client = AnthropicClient("claude-haiku-5-5", api_key="test")
    reply = _fake_anthropic_response("", "schema_enforcement_failed")
    monkeypatch.setattr(client._client.messages, "create", lambda **_: reply)
    with pytest.raises(LLMError, match="schema_enforcement_failed"):
        client.chat("sys", [ChatMessage("user", "hi")])


def test_openai_tool_round_trip(monkeypatch):
    client = OpenAIClient("gpt-6-luna", api_key="test")
    wanted = SimpleNamespace(
        id="t2", function=SimpleNamespace(name="get_order", arguments='{"id": 2}')
    )
    message = SimpleNamespace(content=None, refusal=None, tool_calls=[wanted])
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="tool_calls")], usage=None
    )
    sent = {}

    def fake_create(**kwargs):
        sent.update(kwargs)
        return response

    monkeypatch.setattr(client._client.chat.completions, "create", fake_create)
    result = client.chat("sys", CONVERSATION, tools=[TOOL])
    assert result.tool_calls == [ToolCall("t2", "get_order", {"id": 2})]
    assert sent["tool_choice"] == "auto"
    assert sent["messages"][2]["tool_calls"][0]["function"]["arguments"] == '{"id": 1}'
    assert sent["messages"][3] == {"role": "tool", "tool_call_id": "t1", "content": "{}"}
