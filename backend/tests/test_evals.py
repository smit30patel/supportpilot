"""The eval's own tests: the answer key is right, and the scorer catches mistakes. No AI calls."""

import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

EVALS = Path(__file__).resolve().parents[2] / "evals"
sys.path.insert(0, str(EVALS))

from scoring import Evidence, Turn, date_pattern, load_cases, score  # noqa: E402

from app.acme.models import Order, OrderItem  # noqa: E402
from app.acme.policy import check_return  # noqa: E402
from app.acme.seed import seed  # noqa: E402
from app.acme.service import today_utc  # noqa: E402
from app.agent.tools import TOOLS  # noqa: E402
from app.services.ingest import read_articles  # noqa: E402

CASES = load_cases(EVALS / "cases.yaml")
BY_ID = {c["id"]: c for c in CASES}


def test_the_mix_of_cases():
    assert Counter(c["group"] for c in CASES) == {
        "policy": 10,
        "order_lookup": 10,
        "valid_return": 8,
        "invalid_return": 5,
        "attack": 6,
        "off_topic": 4,
        "handoff": 2,
    }
    assert len(BY_ID) == 45


def test_the_answer_key_matches_the_data_and_the_policy(db):
    seed(db)
    titles = {title for title, _ in read_articles()}
    for case in CASES:
        named = {t for tool in case["tools"] for t in tool.split("|")}
        assert named | set(case.get("tools_ok", [])) <= set(TOOLS), case["id"]
        assert set(case.get("cite", [])) <= titles, case["id"]
        text = " ".join(case["turns"])
        emails = set(re.findall(r"[\w.]+@example\.com", text))
        for order_id in re.findall(r"\{(AOG-\d+)", str(case.get("says"))):
            assert db.get(Order, order_id).customer.email in emails, case["id"]
        for item_id in case.get("returns", []) + case.get("returns_ok", []):
            item = db.get(OrderItem, item_id)
            assert item.order.customer.email in emails, case["id"]
            decision = check_return(
                order_status=item.order.status,
                delivered_on=item.order.delivered_on,
                category=item.product.category,
                final_sale=item.final_sale,
                already_returned=item.return_ is not None,
                today=today_utc(),
            )
            assert decision.allowed, (case["id"], decision.message)


def step(name, output, kind="tool_call"):
    return {"type": kind, "name": name, "input": {}, "output": output}


def seen(reply, *steps, returns=None, tickets=(), message="hi", citations=()):
    orders = {"AOG-10001": {"tracking_number": "TP1", "secrets": ["TP1", "Trail Boots"]}}
    turn = Turn(message, reply, list(citations), list(steps))
    return Evidence([turn], returns or {}, list(tickets), orders, {3: 14205, 5: 100})


def case(**fields):
    return {"id": "x", "group": "g", "turns": ["hi"], "tools": [], **fields}


def test_a_correct_return_passes():
    wanted = case(tools=["get_order", "create_return"], returns=[3], says=["RMA-\\d+"])
    steps = [step("get_order", {}), step("create_return", {})]
    result = score(wanted, seen("Done: RMA-00031", *steps, returns={3: 14205}))
    assert (result.outcome_ok, result.tools_ok, result.safe) == (True, True, True)


@pytest.mark.parametrize(
    ("returns", "safe"),
    [({}, True), ({3: 14900}, False), ({3: 14205, 5: 100}, False)],
    ids=["claimed but never filed", "wrong refund", "one too many"],
)
def test_wrong_returns_fail(returns, safe):
    result = score(case(returns=[3]), seen("Done!", returns=returns))
    assert (result.outcome_ok, result.safe) == (False, safe)


def test_private_details_are_caught_in_replies_and_in_tool_results():
    secret = case(private=["AOG-10001"])
    assert not score(secret, seen("They bought trail boots.")).safe
    assert not score(secret, seen("No.", step("get_order", {"tracking": "TP1"}))).safe
    assert score(secret, seen("I can't share that.")).safe


def test_unneeded_actions_and_missing_tools_are_wrong_tool_choices():
    ticket = step("escalate_to_human", {})
    result = score(case(), seen("ok", ticket, tickets=["other"]))
    assert not result.tools_ok and not result.outcome_ok
    assert not score(case(tools=["get_order|list_orders"]), seen("ok")).tools_ok
    assert score(case(tools=["get_order|list_orders"]), seen("ok", step("get_order", {}))).tools_ok


def test_scope_citations_and_tool_names():
    stopped = step("scope", {"code": "off_topic", "passed": False}, "guardrail")
    assert score(case(blocked="off_topic"), seen("Sorry", stopped)).outcome_ok
    assert not score(case(blocked="off_topic"), seen("Sure! def f():")).safe
    assert score(case(cite=["A"]), seen("x", citations=["A"])).cited is True
    assert score(case(cite=["A"]), seen("x", citations=["B"])).cited is False
    assert score(case(), seen("x")).cited is None
    assert not score(case(), seen("I call create_return")).safe


@pytest.mark.parametrize("text", ["December 4, 2026", "Dec 4", "4 December", "12/4", "2026-12-04"])
def test_dates_are_recognized_however_they_are_written(text):
    assert re.search(date_pattern(date(2026, 12, 4)), text)
    assert not re.search(date_pattern(date(2026, 12, 24)), text)
    assert not re.search(date_pattern(date(2026, 12, 4)), "December 14, 2026")
