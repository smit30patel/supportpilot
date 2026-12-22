"""Request and response models for the Acme API."""

from datetime import date

from pydantic import BaseModel, Field


class ItemOut(BaseModel):
    item_id: int
    product: str
    category: str
    size: str | None
    quantity: int
    unit_price_usd: float
    final_sale: bool
    return_status: str | None  # null = no return filed


class OrderSummary(BaseModel):
    order_id: str
    status: str
    ordered_on: date
    estimated_delivery_on: date | None
    delivered_on: date | None
    total_usd: float
    item_names: list[str]


class OrderOut(BaseModel):
    order_id: str
    status: str
    ordered_on: date
    estimated_delivery_on: date | None
    delivered_on: date | None
    tracking_number: str | None
    total_usd: float
    items: list[ItemOut]


class ReturnRequest(BaseModel):
    order_id: str = Field(max_length=32)
    item_id: int
    reason: str = Field(min_length=1, max_length=500)
    email: str = Field(max_length=255)


class ReturnOut(BaseModel):
    return_id: str
    order_id: str
    item_id: int
    product: str
    status: str
    price_paid_usd: float
    label_fee_usd: float
    refund_usd: float  # price paid minus the label fee
    message: str


class ReturnPolicyOut(BaseModel):
    window_days: int
    window_starts: str
    condition: str
    final_sale_returnable: bool
    excluded_categories: list[str]
    return_label_fee_usd: float
