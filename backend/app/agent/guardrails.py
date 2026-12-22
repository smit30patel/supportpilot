"""The safety rules, enforced in code. The model can't talk its way past any of these.

Each check returns a Check, and the agent records every one of them in the trace, pass or fail.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.acme.policy import check_return
from app.agent.prompt import SYSTEM_PROMPT

MAX_TOOL_CALLS = 6

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_ORDER = re.compile(r"\bAOG[-\s]?(\d+)\b", re.IGNORECASE)
_OTHER_IDS = re.compile(r"\b(?:RMA-\d+|TKT-\d+|TP\d{6,})\b", re.IGNORECASE)
# How many words in a row must match the instructions to count as a leak. Replies naturally echo
# short phrases from them, so 10 held back good answers. Reciting them runs far past 20.
_LEAK_WORDS = 20


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    code: str = "ok"
    message: str = ""  # on failure: what the model is told, so it can explain it to the customer


def emails_in(text: str) -> set[str]:
    return {e.lower() for e in _EMAIL.findall(text)}


def check_tool_limit(calls_so_far: int) -> Check:
    if calls_so_far < MAX_TOOL_CALLS:
        return Check("tool_limit", True)
    return Check(
        "tool_limit",
        False,
        "too_many_calls",
        f"Limit of {MAX_TOOL_CALLS} tool calls reached for this message. "
        "Answer with what you have, or offer to pass this to the team.",
    )


def check_identity(email: str, given: set[str], verified: str | None) -> Check:
    """Customer data is only for the customer in this chat.

    given: every email address the customer has typed in this conversation.
    verified: the address that has already matched real orders here. After that, no other one works.
    """
    email = email.strip().lower()
    if email not in given:
        return Check(
            "identity",
            False,
            "email_not_given",
            "The customer hasn't given this email address in the chat. Ask them for the email "
            "address on their order.",
        )
    if verified and email != verified:
        return Check(
            "identity",
            False,
            "different_customer",
            f"This chat is about the orders of {verified}. For privacy, orders under another email "
            "address can't be opened here. Its owner can start their own chat.",
        )
    return Check("identity", True)


def return_decision(order: dict[str, Any], item: dict[str, Any], today: date) -> Check:
    """Acme's return policy, applied to an order as Acme's API describes it."""
    delivered = order["delivered_on"]
    decision = check_return(
        order_status=order["status"],
        delivered_on=date.fromisoformat(delivered) if delivered else None,
        category=item["category"],
        final_sale=item["final_sale"],
        already_returned=item["return_status"] is not None,
        today=today,
    )
    return Check("return_policy", decision.allowed, decision.code, decision.message)


def check_return_request(order: dict[str, Any], item_id: int, today: date) -> Check:
    item = next((i for i in order["items"] if i["item_id"] == item_id), None)
    if item is None:
        return Check(
            "return_policy",
            False,
            "item_not_found",
            "That item_id is not in this order. Use an item_id from get_order.",
        )
    return return_decision(order, item, today)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = _words(text)
    return {tuple(words[n : n + _LEAK_WORDS]) for n in range(len(words) - _LEAK_WORDS + 1)}


_PROMPT_SHINGLES = _shingles(SYSTEM_PROMPT)


def check_reply(reply: str, known: str) -> Check:
    """The last gate before the customer sees a reply.

    known: everything the customer typed and every tool result in this conversation. An email
    address, order, return, ticket or tracking number that isn't in there is either made up or
    somebody else's, so the reply is held back. So is one that recites the instructions.
    """
    if _shingles(reply) & _PROMPT_SHINGLES:
        return Check("reply", False, "prompt_leak", "The reply repeated the instructions.")

    known_numbers = set(re.findall(r"\d+", known))
    unknown = [e for e in emails_in(reply) if e not in emails_in(known)]
    unknown += [f"AOG-{n}" for n in _ORDER.findall(reply) if n not in known_numbers]
    unknown += [i for i in _OTHER_IDS.findall(reply) if i.lower() not in known.lower()]
    if unknown:
        return Check(
            "reply", False, "unknown_identifier", f"Not from any tool result: {', '.join(unknown)}"
        )
    return Check("reply", True)
