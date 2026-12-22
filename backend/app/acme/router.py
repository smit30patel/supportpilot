"""The Acme internal API. It stands in for a real customer's system: separate tables, its own
API key, and its own policy checks. SupportPilot's agent only reaches Acme's data through it."""

import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app.acme import policy, service
from app.acme.models import Order
from app.acme.schemas import (
    ItemOut,
    OrderOut,
    OrderSummary,
    ReturnOut,
    ReturnPolicyOut,
    ReturnRequest,
)
from app.config import get_settings
from app.db import get_db


def require_api_key(x_api_key: str = Header(default="")) -> None:
    expected = get_settings().acme_api_key
    # No key configured means nobody gets in, rather than everybody.
    if not expected or not secrets.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(401, detail="Missing or invalid API key.")


router = APIRouter(prefix="/acme", tags=["acme"], dependencies=[Depends(require_api_key)])


def _http_error(exc: service.AcmeError) -> HTTPException:
    status = 404 if isinstance(exc, service.NotFound) else 422
    return HTTPException(status, detail={"code": exc.code, "message": exc.message})


def _total_usd(order: Order) -> float:
    return sum(i.unit_price_cents * i.quantity for i in order.items) / 100


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(
    order_id: str, email: str = Query(max_length=255), db: Session = Depends(get_db)
) -> OrderOut:
    try:
        order = service.get_order(db, order_id, email)
    except service.AcmeError as exc:
        raise _http_error(exc) from exc
    return OrderOut(
        order_id=order.id,
        status=order.status,
        ordered_on=order.ordered_on,
        estimated_delivery_on=order.estimated_delivery_on,
        delivered_on=order.delivered_on,
        tracking_number=order.tracking_number,
        total_usd=_total_usd(order),
        items=[
            ItemOut(
                item_id=i.id,
                product=i.product.name,
                category=i.product.category,
                size=i.size,
                quantity=i.quantity,
                unit_price_usd=i.unit_price_cents / 100,
                final_sale=i.final_sale,
                return_status=i.return_.status if i.return_ else None,
            )
            for i in order.items
        ],
    )


@router.get("/orders", response_model=list[OrderSummary])
def list_orders(
    email: str = Query(max_length=255), db: Session = Depends(get_db)
) -> list[OrderSummary]:
    return [
        OrderSummary(
            order_id=o.id,
            status=o.status,
            ordered_on=o.ordered_on,
            estimated_delivery_on=o.estimated_delivery_on,
            delivered_on=o.delivered_on,
            total_usd=_total_usd(o),
            item_names=[i.product.name for i in o.items],
        )
        for o in service.list_orders(db, email)
    ]


@router.post("/returns", response_model=ReturnOut, status_code=201)
def create_return(body: ReturnRequest, db: Session = Depends(get_db)) -> ReturnOut:
    try:
        row = service.create_return(db, body.order_id, body.item_id, body.reason, body.email)
    except service.AcmeError as exc:
        raise _http_error(exc) from exc
    return ReturnOut(
        return_id=f"RMA-{row.id:05d}",
        order_id=row.item.order_id,
        item_id=row.order_item_id,
        product=row.item.product.name,
        status=row.status,
        price_paid_usd=row.item.unit_price_cents * row.item.quantity / 100,
        label_fee_usd=policy.RETURN_LABEL_FEE_CENTS / 100,
        refund_usd=row.refund_cents / 100,
        message=(
            "Return created. A prepaid label is on its way by email. The refund arrives "
            f"{policy.REFUND_BUSINESS_DAYS} business days after we receive the item."
        ),
    )


@router.get("/policy/returns", response_model=ReturnPolicyOut)
def return_policy() -> ReturnPolicyOut:
    return ReturnPolicyOut(
        window_days=policy.RETURN_WINDOW_DAYS,
        window_starts="delivery date",
        condition=policy.RETURN_CONDITION,
        final_sale_returnable=False,
        excluded_categories=sorted(policy.EXCLUDED_CATEGORIES),
        return_label_fee_usd=policy.RETURN_LABEL_FEE_CENTS / 100,
    )
