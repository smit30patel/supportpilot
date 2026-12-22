"""Acme's business logic: finding orders and filing returns."""

from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.acme import policy
from app.acme.models import Customer, Order, OrderItem, Return


class AcmeError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class NotFound(AcmeError):
    pass


class PolicyViolation(AcmeError):
    pass


def today_utc() -> date:
    return datetime.now(UTC).date()


def normalize_order_id(raw: str) -> str:
    """Accept what people type: '#aog-10001', 'AOG 10001' or just '10001'."""
    text = raw.strip().lstrip("#").strip().upper().replace(" ", "-")
    return f"AOG-{text}" if text.isdigit() else text


def _orders_for(email: str):
    return (
        select(Order)
        .join(Order.customer)
        .where(func.lower(Customer.email) == email.strip().lower())
        .options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.items).selectinload(OrderItem.return_),
        )
    )


def get_order(db: Session, order_id: str, email: str) -> Order:
    order = db.scalar(_orders_for(email).where(Order.id == normalize_order_id(order_id)))
    if order is None:
        # Same answer for "no such order" and "someone else's order", so nobody can probe for
        # which order numbers exist.
        raise NotFound("order_not_found", "No order with that number was found for this email.")
    return order


def list_orders(db: Session, email: str) -> list[Order]:
    return list(db.scalars(_orders_for(email).order_by(Order.ordered_on.desc(), Order.id.desc())))


def create_return(
    db: Session, order_id: str, item_id: int, reason: str, email: str, today: date | None = None
) -> Return:
    order = get_order(db, order_id, email)
    item = next((i for i in order.items if i.id == item_id), None)
    if item is None:
        raise NotFound("item_not_found", "That item is not part of this order.")

    decision = policy.check_return(
        order_status=order.status,
        delivered_on=order.delivered_on,
        category=item.product.category,
        final_sale=item.final_sale,
        already_returned=item.return_ is not None,
        today=today or today_utc(),
    )
    if not decision.allowed:
        raise PolicyViolation(decision.code, decision.message)

    row = Return(
        order_item_id=item.id,
        reason=reason.strip(),
        refund_cents=policy.refund_cents(item.unit_price_cents, item.quantity),
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:  # two requests raced; the unique constraint let one through
        db.rollback()
        raise PolicyViolation(
            "already_returned", "A return has already been filed for this item."
        ) from exc
    return row
