"""The five things the agent can do, as the model sees them."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import ToolSpec


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchHelpCenter(_Args):
    """Search Acme's help center for policies, shipping, sizing, payment, warranty and product
    care. Returns the 4 closest articles."""

    query: str = Field(description="The topic in plain words, e.g. 'how to return an item'")


class GetOrder(_Args):
    """Get one order: status, dates, tracking number and items. Each item comes with its item_id
    and whether it can be returned today."""

    order_id: str = Field(description="Order number, e.g. AOG-10001")
    email: str = Field(description="The email address the customer gave in this chat")


class ListOrders(_Args):
    """List all orders of the customer, newest first. Use it when they don't have an order number.
    Call get_order next for item details."""

    email: str = Field(description="The email address the customer gave in this chat")


class CreateReturn(_Args):
    """File a return for one item. This is a real action: a label is emailed and a refund is
    started. Call get_order first to find the item_id."""

    order_id: str = Field(description="Order number, e.g. AOG-10001")
    item_id: int = Field(description="The item_id from get_order")
    reason: str = Field(description="Why the customer is returning it, in their words")
    email: str = Field(description="The email address the customer gave in this chat")


class EscalateToHuman(_Args):
    """Pass the conversation to Acme's support team by opening a ticket."""

    summary: str = Field(
        description="Two or three sentences for the team: what the customer needs, the order and "
        "item, and what was already tried"
    )
    reason: Literal[
        "customer_asked",
        "exchange",
        "order_change_or_cancellation",
        "warranty_claim",
        "wrong_or_damaged_item",
        "lost_package",
        "other",
    ]


TOOLS: dict[str, type[_Args]] = {
    "search_help_center": SearchHelpCenter,
    "get_order": GetOrder,
    "list_orders": ListOrders,
    "create_return": CreateReturn,
    "escalate_to_human": EscalateToHuman,
}


def _spec(name: str, model: type[_Args]) -> ToolSpec:
    schema: dict[str, Any] = model.model_json_schema()
    description = " ".join(schema.pop("description").split())
    return ToolSpec(name, description, schema)


TOOL_SPECS = [_spec(name, model) for name, model in TOOLS.items()]
