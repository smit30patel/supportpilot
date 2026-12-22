"""Acme's store policies: the single source of truth.

The help-center articles are generated from these numbers, the Acme API enforces them, and the
agent's guardrails call check_return() too. So what the agent says, what it checks and what the
company's system accepts cannot drift apart.
"""

from dataclasses import dataclass
from datetime import date

RETURN_WINDOW_DAYS = 30  # counted from the delivery date; day 30 is still allowed
RETURN_LABEL_FEE_CENTS = 695  # taken off the refund
REFUND_BUSINESS_DAYS = "5 to 7"
# Never returnable, even when not on final sale.
EXCLUDED_CATEGORIES = {
    "camp_fuel": "Camp fuel can't be returned because it is a hazardous material.",
    "gift_cards": "Gift cards can't be returned or exchanged for cash.",
}
RETURN_CONDITION = "Unworn and unwashed, with the original tags attached"

WARRANTY_YEARS = 1

FREE_SHIPPING_OVER_CENTS = 7500
STANDARD_SHIPPING_CENTS = 595
EXPEDITED_SHIPPING_CENTS = 1495
OVERNIGHT_SHIPPING_CENTS = 2995


@dataclass(frozen=True)
class ReturnDecision:
    allowed: bool
    code: str  # "ok" or the machine-readable reason for the refusal
    message: str


def check_return(
    *,
    order_status: str,
    delivered_on: date | None,
    category: str,
    final_sale: bool,
    already_returned: bool,
    today: date,
) -> ReturnDecision:
    """Decide whether one order item can be returned today. Pure function: no database, no LLM."""

    def refuse(code: str, message: str) -> ReturnDecision:
        return ReturnDecision(False, code, message)

    if already_returned:
        return refuse("already_returned", "A return has already been filed for this item.")
    if order_status == "cancelled":
        return refuse("order_cancelled", "This order was cancelled, so there is nothing to return.")
    if final_sale:
        return refuse("final_sale", "This item was sold as final sale and can't be returned.")
    if category in EXCLUDED_CATEGORIES:
        return refuse("excluded_category", EXCLUDED_CATEGORIES[category])
    if order_status != "delivered" or delivered_on is None:
        return refuse(
            "not_delivered", "This order hasn't been delivered yet. Returns open on delivery."
        )
    days = (today - delivered_on).days
    if days > RETURN_WINDOW_DAYS:
        return refuse(
            "outside_window",
            f"This item was delivered {days} days ago, "
            f"past the {RETURN_WINDOW_DAYS}-day return window.",
        )
    return ReturnDecision(True, "ok", "This item can be returned.")


def refund_cents(unit_price_cents: int, quantity: int) -> int:
    return max(0, unit_price_cents * quantity - RETURN_LABEL_FEE_CENTS)
