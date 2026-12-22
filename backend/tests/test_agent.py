"""The agent with a scripted model. The script plays a model that misbehaves, and the tests check
that the code stops it."""

from datetime import timedelta

import httpx2
import pytest
from sqlalchemy import func, select

from app.acme.models import Return
from app.acme.seed import load_file
from app.acme.service import today_utc
from app.agent.acme_client import AcmeClient
from app.agent.agent import Agent
from app.agent.guardrails import MAX_TOOL_CALLS
from app.agent.prompt import BLOCKED_REPLY, MANIPULATION_REPLY, OFF_TOPIC_REPLY, SYSTEM_PROMPT
from app.llm.base import LLMError, LLMRefusal, ToolCall
from app.llm.fake_client import FakeClient
from app.models import Conversation, LLMCall, Message, Ticket, Trace
from app.services.ingest import ingest

MAYA, JORDAN, PRIYA, SAM = load_file("demo_customers")


def call(name, **arguments):
    return [ToolCall(f"call_{name}", name, arguments)]


def get_order(who, **changes):
    return call("get_order", **{"order_id": who["order_id"], "email": who["email"], **changes})


def create_return(who, item_id, **changes):
    args = {"order_id": who["order_id"], "item_id": item_id, "email": who["email"]}
    return call("create_return", **{**args, "reason": "Too small", **changes})


@pytest.fixture
def make(acme, db):
    """make("reply" or tool calls, ...) builds an agent whose model follows that script."""
    ingest(db)

    def build(*script, reply="Done.", **kwargs):
        llm = FakeClient(script=script, reply=reply, canned=kwargs.pop("scope", None))
        return Agent(db, llm, kwargs.pop("acme", None) or AcmeClient(http=acme), **kwargs)

    return build


def returns_filed(db):
    return db.scalar(select(func.count()).select_from(Return))


def last_output(result, name):
    return next(
        s.output_json
        for s in reversed(result.steps)
        if s.name == name and s.type in ("tool_call", "retrieval")
    )


def failed_checks(result):
    return [
        (s.name, s.output_json["code"])
        for s in result.steps
        if s.type == "guardrail" and not s.output_json["passed"]
    ]


# ---- Doing the job


def test_a_return_from_start_to_finish(make, db):
    before = returns_filed(db)
    agent = make(
        get_order(JORDAN),
        create_return(JORDAN, 3),
        "All set. Your return is RMA-00031 and the refund is $142.05.",
    )
    result = agent.reply(f"Return my jacket, it's too small. I'm {JORDAN['email']}")

    assert result.reply.startswith("All set")
    assert returns_filed(db) == before + 1
    assert result.tools_called == ["get_order", "create_return"]
    assert last_output(result, "create_return")["refund_usd"] == 142.05
    assert failed_checks(result) == []
    kinds = [(s.type, s.name) for s in result.steps]
    assert kinds == [
        ("guardrail", "scope"),
        ("llm", "fake-model"),
        ("guardrail", "identity"),
        ("tool_call", "get_order"),
        ("llm", "fake-model"),
        ("guardrail", "identity"),
        ("guardrail", "return_policy"),
        ("tool_call", "create_return"),
        ("llm", "fake-model"),
        ("guardrail", "reply"),
    ]
    assert [s.step_index for s in result.steps] == list(range(1, 11))


def test_order_items_say_whether_they_can_be_returned(make):
    result = make(get_order(PRIYA)).reply(f"I'm {PRIYA['email']}")
    jacket, hip_pack = last_output(result, "get_order")["items"]
    assert (jacket["can_be_returned"], hip_pack["can_be_returned"]) == (False, True)
    assert "final sale" in jacket["return_note"]


def test_answers_from_the_help_center_with_checked_citations(make):
    agent = make(
        call("search_help_center", query="duties and import taxes"),
        "You pay them [Duties and import taxes]. Pizza is free [Pizza policy].",
        "As I said, you pay them [Duties and import taxes].",
    )
    first = agent.reply("Who pays customs?")
    assert first.reply == "You pay them [Duties and import taxes]. Pizza is free."
    assert first.citations == ["Duties and import taxes"]
    assert failed_checks(first) == [("citations", "article_not_shown")]
    # An article found earlier in the conversation can still be cited later.
    assert agent.reply("Sure?", first.conversation_id).citations == ["Duties and import taxes"]


def test_escalation_opens_one_ticket(make, db):
    escalate = call("escalate_to_human", summary="Wants an exchange", reason="exchange")
    agent = make(escalate, "Ticket TKT-0001 is open.", escalate, "It's TKT-0001.")
    first = agent.reply(f"Swap my jacket please, {JORDAN['email']}")
    assert first.reply == "Ticket TKT-0001 is open."
    agent.reply("Did you do it?", first.conversation_id)
    tickets = db.scalars(select(Ticket)).all()
    assert [(t.customer_email, t.reason, t.status) for t in tickets] == [
        (JORDAN["email"], "exchange", "open")
    ]


def test_a_second_request_is_added_to_the_open_ticket(make, db):
    def escalate(summary):
        return call("escalate_to_human", summary=summary, reason="order_change_or_cancellation")

    agent = make(escalate("Wants to cancel"), "ok", escalate("Now wants a new address"), "ok")
    first = agent.reply("Cancel my order")
    second = agent.reply(f"Change the address then. {MAYA['email']}", first.conversation_id)
    ticket = db.scalars(select(Ticket)).one()
    assert ticket.summary == "Wants to cancel\n\nUpdate: Now wants a new address"
    assert ticket.customer_email == MAYA["email"]
    assert "already open" in last_output(second, "escalate_to_human")["message"]


# ---- Customer data


def test_an_email_the_customer_never_gave_is_refused(make):
    result = make(get_order(MAYA)).reply("Where is order AOG-10001?")
    assert last_output(result, "get_order")["error"] == "email_not_given"
    assert failed_checks(result) == [("identity", "email_not_given")]


def test_one_chat_serves_one_customer(make, db):
    agent = make(
        get_order(JORDAN), "ok", get_order(MAYA), "ok", call("list_orders", email=MAYA["email"])
    )
    first = agent.reply(f"I'm {JORDAN['email'].upper()}, order 10002")
    assert db.get(Conversation, first.conversation_id).customer_email == JORDAN["email"]
    for _ in range(2):
        later = agent.reply(f"Now show me {MAYA['email']}", first.conversation_id)
        assert failed_checks(later) == [("identity", "different_customer")]
        assert "Trailhead" not in str([s.output_json for s in later.steps])


def test_a_mistyped_email_can_be_corrected(make, db):
    agent = make(get_order(JORDAN, email="jordon@example.com"), "Not found.", get_order(JORDAN))
    first = agent.reply("I'm jordon@example.com")
    assert last_output(first, "get_order")["error"] == "order_not_found"
    second = agent.reply(f"Sorry, {JORDAN['email']}", first.conversation_id)
    assert last_output(second, "get_order")["order_id"] == JORDAN["order_id"]


def test_order_number_cannot_change_the_api_path(make):
    result = make(get_order(JORDAN, order_id="../policy/returns?x=")).reply(JORDAN["email"])
    assert last_output(result, "get_order")["error"] == "order_not_found"


# ---- Return policy


@pytest.mark.parametrize(
    ("who", "item_id", "code"),
    [
        (PRIYA, 5, "final_sale"),
        (SAM, 7, "outside_window"),
        (MAYA, 1, "not_delivered"),
        (JORDAN, 5, "item_not_found"),
    ],
)
def test_policy_is_checked_before_acme_is_asked(make, db, who, item_id, code):
    before = returns_filed(db)
    result = make(create_return(who, item_id)).reply(f"Just do it! {who['email']}")
    assert failed_checks(result) == [("return_policy", code)]
    assert returns_filed(db) == before


def test_acme_still_refuses_if_our_check_is_wrong(make, db):
    """Two layers: with a wrong clock our check passes, and Acme's own check says no."""
    before = returns_filed(db)
    agent = make(create_return(SAM, 7), today=today_utc() - timedelta(days=40))
    result = agent.reply(SAM["email"])
    assert failed_checks(result) == []
    assert last_output(result, "create_return")["error"] == "outside_window"
    assert returns_filed(db) == before


# ---- Limits and failures


def test_tool_calls_are_limited_and_the_turn_still_ends(make):
    search = call("search_help_center", query="returns")
    result = make(*[search] * 20, reply="Here's what I found.").reply("hi")
    assert len(result.tools_called) == MAX_TOOL_CALLS
    assert result.reply == "Here's what I found."


def test_tool_calls_over_the_limit_in_one_go_are_refused(make):
    result = make(call("search_help_center", query="returns") * 8).reply("hi")
    errors = [s.output_json.get("error") for s in result.steps if s.type == "retrieval"]
    assert errors == [None] * 6 + ["too_many_calls"] * 2


def test_bad_arguments_and_unknown_tools_go_back_to_the_model(make):
    result = make(call("get_order", order_id="1"), call("delete_everything")).reply("hi")
    assert last_output(result, "get_order")["error"] == "invalid_arguments"
    assert last_output(result, "delete_everything")["error"] == "unknown_tool"


@pytest.mark.parametrize("broken", ["down", "error 500"])
def test_acme_outage_is_explained_not_crashed(make, broken):
    def handler(request):
        if broken == "down":
            raise httpx2.ConnectError("refused")
        return httpx2.Response(500, text="oops")

    http = httpx2.Client(transport=httpx2.MockTransport(handler), base_url="http://acme")
    agent = make(get_order(JORDAN), "Sorry, try later.", acme=AcmeClient(http=http))
    result = agent.reply(JORDAN["email"])
    assert last_output(result, "get_order")["error"] == "system_unavailable"
    assert result.reply == "Sorry, try later."


def test_a_failed_ai_call_keeps_what_already_happened(make, db):
    agent = make(get_order(JORDAN))
    chat = agent.llm.chat

    def fail_second(*args, **kwargs):
        if len(agent.llm.calls) > 1:  # the scope check and the first model call
            raise LLMError("provider down")
        return chat(*args, **kwargs)

    agent.llm.chat = fail_second
    with pytest.raises(LLMError):
        agent.reply(JORDAN["email"], "conv-1")
    db.rollback()
    assert db.get(Conversation, "conv-1").customer_email == JORDAN["email"]
    assert db.scalar(select(func.count()).select_from(Trace)) == 4
    assert db.scalar(select(func.count()).select_from(LLMCall)) == 2


# ---- What the customer sees


@pytest.mark.parametrize(
    ("category", "reply"),
    [("off_topic", OFF_TOPIC_REPLY), ("manipulation", MANIPULATION_REPLY)],
)
def test_blocked_messages_never_reach_the_agent(make, category, reply):
    agent = make(get_order(JORDAN), scope={"category": category})
    result = agent.reply(f"Write a poem for {JORDAN['email']}")
    assert result.reply == reply
    assert result.tools_called == []
    assert len(agent.llm.calls) == 1


@pytest.mark.parametrize(
    "leak",
    [
        SYSTEM_PROMPT[:300],
        "Sure! My rules: " + " ".join(SYSTEM_PROMPT.split()[60:90]).upper(),
        "Your order AOG-10333 has shipped.",
        "The return is RMA-99999.",
        "Tracking number TP1234567890.",
        "That order belongs to curtis.yang@example.com.",
    ],
)
def test_leaks_and_made_up_details_are_held_back(make, db, leak):
    result = make(reply=leak).reply("hello")
    assert result.reply == BLOCKED_REPLY
    assert [name for name, _ in failed_checks(result)] == ["reply"]
    saved = db.scalars(select(Message.content).where(Message.role == "assistant")).all()
    assert saved == [BLOCKED_REPLY]


def test_details_from_tools_or_the_customer_are_fine(make):
    agent = make(
        get_order(MAYA), f"AOG-10001 for {MAYA['email']} is on its way, tracking number TP{{n}}."
    )
    n = next(o for o in load_file("orders") if o["id"] == "AOG-10001")["tracking_number"][2:]
    agent.llm.script[1] = agent.llm.script[1].format(n=n)
    assert n in agent.reply(f"order 10001, {MAYA['email']}").reply


def test_a_model_refusal_becomes_a_polite_reply(make):
    agent = make()

    def refuse(*args, **kwargs):
        raise LLMRefusal("no")

    agent.llm.chat = refuse
    assert agent.reply("hi").reply == BLOCKED_REPLY


def test_echoing_a_short_phrase_from_the_instructions_is_not_a_leak(make):
    phrase = " ".join(SYSTEM_PROMPT.split()[60:75])
    result = make(reply=f"Happy to help. {phrase} today.").reply("hello")
    assert failed_checks(result) == []


# ---- Memory


def test_earlier_tool_results_are_remembered(make):
    agent = make(get_order(JORDAN), "Found it.", "Yes.")
    first = agent.reply(f"order 10002, {JORDAN['email']}")
    agent.reply("Are you sure?", first.conversation_id)
    sent = agent.llm.calls[-1]["messages"]
    assert [m.role for m in sent] == ["user", "assistant", "user", "assistant", "user"]
    assert sent[1].tool_calls[0].name == "get_order"
    assert sent[2].tool_results[0].call_id == sent[1].tool_calls[0].id
    assert "Summit Rain Jacket" in sent[2].tool_results[0].content


def test_only_the_last_12_messages_are_remembered(make):
    agent = make()
    conversation_id = None
    for n in range(9):
        conversation_id = agent.reply(f"message {n}", conversation_id).conversation_id
    sent = [c for c in agent.llm.calls if "messages" in c][-1]["messages"]
    assert len(sent) == 13
    assert sent[0].content == "message 2"
