"""Load the generated Acme data (samples/acme/*.json) into the database.

The files store "days ago" instead of dates. Loading turns them into real dates counted back from
today, so an order that was delivered 9 days ago is still 9 days old whenever the demo runs.
Loading also wipes returns filed by earlier visitors, which resets the demo.

    python -m app.acme.seed              # always reload
    python -m app.acme.seed --if-stale   # reload only if last loaded on an earlier day
"""

import argparse
import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, insert, text
from sqlalchemy.orm import Session

from app.acme.models import Customer, Order, OrderItem, Product, Return, SeedInfo
from app.acme.service import today_utc
from app.config import get_settings
from app.db import SessionLocal


def load_file(name: str) -> list[dict[str, Any]]:
    path = Path(get_settings().samples_dir) / "acme" / f"{name}.json"
    return json.loads(path.read_text())


def seed(db: Session, today: date | None = None) -> dict[str, int]:
    """Replace all Acme data, in one transaction."""
    today = today or today_utc()

    def day(days_ago: int | None) -> date | None:
        return None if days_ago is None else today - timedelta(days=days_ago)

    customers, products = load_file("customers"), load_file("products")
    orders, items, returns = [], [], []
    for o in load_file("orders"):
        orders.append(
            {
                "id": o["id"],
                "customer_id": o["customer_id"],
                "status": o["status"],
                "ordered_on": day(o["ordered_days_ago"]),
                "estimated_delivery_on": day(o["estimated_delivery_days_ago"]),
                "delivered_on": day(o["delivered_days_ago"]),
                "tracking_number": o["tracking_number"],
            }
        )
        items += [{**i, "order_id": o["id"]} for i in o["items"]]
    for r in load_file("returns"):
        created = datetime.combine(today - timedelta(days=r.pop("created_days_ago")), time(12), UTC)
        returns.append({**r, "created_at": created})

    for model in (Return, OrderItem, Order, Product, Customer, SeedInfo):
        db.execute(delete(model))
    rows: list[tuple[Any, list[dict[str, Any]]]] = [
        (Customer, customers),
        (Product, products),
        (Order, orders),
        (OrderItem, items),
        (Return, returns),
        (SeedInfo, [{"id": 1, "anchor_date": today}]),
    ]
    for model, data in rows:
        db.execute(insert(model), data)
    if db.get_bind().dialect.name == "postgresql":
        # We inserted explicit ids, so move the counter past them for new returns.
        db.execute(
            text(
                "SELECT setval(pg_get_serial_sequence('returns', 'id'), "
                "(SELECT max(id) FROM returns))"
            )
        )
    db.commit()
    return {model.__tablename__: len(data) for model, data in rows}


def is_stale(db: Session, today: date | None = None) -> bool:
    info = db.get(SeedInfo, 1)
    return info is None or info.anchor_date != (today or today_utc())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--if-stale", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        if args.if_stale and not is_stale(db):
            print("Acme data is already up to date.")
            return
        print("Loaded Acme data:", seed(db))


if __name__ == "__main__":
    main()
