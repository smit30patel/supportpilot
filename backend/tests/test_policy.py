from datetime import date, timedelta

import pytest

from app.acme.policy import check_return, refund_cents

TODAY = date(2026, 12, 22)


def decide(**overrides):
    args = {
        "order_status": "delivered",
        "delivered_on": TODAY - timedelta(days=9),
        "category": "outerwear",
        "final_sale": False,
        "already_returned": False,
        "today": TODAY,
    }
    return check_return(**{**args, **overrides})


def test_normal_item_can_be_returned():
    assert decide().allowed


@pytest.mark.parametrize(("days", "allowed"), [(0, True), (30, True), (31, False)])
def test_window_edges(days, allowed):
    decision = decide(delivered_on=TODAY - timedelta(days=days))
    assert decision.allowed is allowed
    if not allowed:
        assert decision.code == "outside_window"
        assert "31 days ago" in decision.message


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"final_sale": True}, "final_sale"),
        ({"category": "camp_fuel"}, "excluded_category"),
        ({"category": "gift_cards"}, "excluded_category"),
        ({"order_status": "shipped", "delivered_on": None}, "not_delivered"),
        ({"order_status": "cancelled", "delivered_on": None}, "order_cancelled"),
        ({"already_returned": True}, "already_returned"),
    ],
)
def test_refusals(overrides, code):
    decision = decide(**overrides)
    assert not decision.allowed
    assert decision.code == code


def test_refund_takes_off_the_label_fee_but_never_goes_negative():
    assert refund_cents(14900, 1) == 14205
    assert refund_cents(2200, 2) == 3705
    assert refund_cents(500, 1) == 0
