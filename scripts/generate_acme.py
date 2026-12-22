"""Generate the fake company, Acme Outdoor Gear. Everything is synthetic.

    cd backend && uv run python ../scripts/generate_acme.py

Writes samples/help_center/*.md (40 articles) and samples/acme/*.json (25 products,
150 customers, 400 orders and the returns already filed). The seed is fixed, so the same
command always writes identical files. Dates are stored as "days ago"; see app/acme/seed.py.
"""

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

from faker import Faker

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from acme_articles import ARTICLES  # noqa: E402

from app.acme.policy import RETURN_WINDOW_DAYS, refund_cents  # noqa: E402

SEED = 42
N_CUSTOMERS = 150
N_ORDERS = 400
HISTORY_DAYS = 120
N_RETURNS = 30

CLOTHING = ["XS", "S", "M", "L", "XL"]
SHOES = ["7", "8", "9", "10", "11", "12"]
TORSO = ["S/M", "M/L"]

# (name, category, price in cents, sizes)
PRODUCTS: list[tuple[str, str, int, list[str] | None]] = [
    ("Summit Rain Jacket", "outerwear", 14900, CLOTHING),
    ("Summit Down Jacket", "outerwear", 22900, CLOTHING),
    ("Summit Fleece", "outerwear", 8900, CLOTHING),
    ("Summit Wind Shell", "outerwear", 9900, CLOTHING),
    ("Summit Insulated Vest", "outerwear", 11900, CLOTHING),
    ("Trailhead Mid Hiking Boots", "footwear", 16900, SHOES),
    ("Trailhead Low Hiking Shoes", "footwear", 12900, SHOES),
    ("Trailhead Trail Runners", "footwear", 11900, SHOES),
    ("Trailhead Winter Boots", "footwear", 19900, SHOES),
    ("Trailhead Camp Sandals", "footwear", 5900, SHOES),
    ("Ridgeline 22 Daypack", "packs", 8900, None),
    ("Ridgeline 38 Pack", "packs", 15900, TORSO),
    ("Ridgeline 55 Pack", "packs", 21900, TORSO),
    ("Ridgeline 70 Pack", "packs", 25900, TORSO),
    ("Ridgeline Hip Pack", "packs", 3900, None),
    ("Basecamp 2-Person Tent", "camping", 27900, None),
    ("Basecamp 3-Person Tent", "camping", 34900, None),
    ("Basecamp 20F Sleeping Bag", "camping", 18900, None),
    ("Basecamp Sleeping Pad", "camping", 9900, None),
    ("Basecamp Camp Stove", "camping", 6900, None),
    ("Basecamp Headlamp", "camping", 4500, None),
    ("Merino Hiking Socks", "accessories", 2200, ["S", "M", "L"]),
    ("Insulated Water Bottle", "accessories", 2800, None),
    ("Camp Fuel Canister", "camp_fuel", 800, None),
    ("Acme Gift Card", "gift_cards", 5000, None),
]
PRODUCT_ID = {p[0]: n for n, p in enumerate(PRODUCTS, start=1)}

# The first customers and orders are written by hand, so the demo always has one clear example of
# each story: (name, city, state, ordered days ago, delivered days ago, items, suggested question).
# Items are (product, size, final sale).
DEMO: list[tuple[str, str, str, int, int | None, list[tuple[str, str | None, bool]], str]] = [
    (
        "Maya Chen", "Portland", "OR", 3, None,
        [("Trailhead Mid Hiking Boots", "8", False), ("Merino Hiking Socks", "M", False)],
        "Where's my order?",
    ),
    (
        "Jordan Lee", "Denver", "CO", 13, 9,
        [("Summit Rain Jacket", "M", False), ("Insulated Water Bottle", None, False)],
        "I want to return my jacket",
    ),
    (
        "Priya Nair", "Austin", "TX", 16, 12,
        [("Summit Down Jacket", "S", True), ("Ridgeline Hip Pack", None, False)],
        "Can I return a final-sale item?",
    ),
    (
        "Sam Ortiz", "Boise", "ID", 51, 47,
        [("Ridgeline 38 Pack", "M/L", False), ("Basecamp Headlamp", None, False)],
        "What's your warranty?",
    ),
]  # fmt: skip

RETURN_REASONS = [
    "Too small", "Too large", "Didn't like the color", "Ordered the wrong item",
    "Arrived too late for my trip", "Changed my mind", "Not what I expected",
]  # fmt: skip


def make_customers(rng: random.Random, fake: Faker) -> list[dict[str, Any]]:
    rows = [{"id": n, "name": d[0], "city": d[1], "state": d[2]} for n, d in enumerate(DEMO, 1)]
    names = {r["name"] for r in rows}
    while len(rows) < N_CUSTOMERS:
        name = f"{fake.first_name()} {fake.last_name()}"
        if name in names:  # unique names give unique emails
            continue
        names.add(name)
        state = fake.state_abbr(include_territories=False, include_freely_associated_states=False)
        rows.append({"id": len(rows) + 1, "name": name, "city": fake.city(), "state": state})
    for r in rows:
        # example.com is reserved, so these addresses can never belong to a real person.
        r["email"] = str(r["name"]).lower().replace(" ", ".").replace("'", "") + "@example.com"
    return rows


def make_orders(rng: random.Random) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = []
    next_item_id = 1

    def add(customer_id: int, ordered: int, transit: int, items: list, cancelled=False) -> None:
        """transit = days from order to delivery; a delivery still ahead gives negative days ago."""
        nonlocal next_item_id
        due = ordered - transit
        if cancelled:
            status = "cancelled"
        elif due >= 0:
            status = "delivered"
        else:
            status = "processing" if ordered <= 1 else "shipped"
        rows = []
        for product, size, final_sale, quantity in items:
            price = PRODUCTS[PRODUCT_ID[product] - 1][2]
            rows.append(
                {
                    "id": next_item_id,
                    "product_id": PRODUCT_ID[product],
                    "size": size,
                    "quantity": quantity,
                    "unit_price_cents": price * 6 // 10 if final_sale else price,  # 40% off
                    "final_sale": final_sale,
                }
            )
            next_item_id += 1
        has_shipped = status in ("shipped", "delivered")
        orders.append(
            {
                "id": f"AOG-{10001 + len(orders)}",
                "customer_id": customer_id,
                "status": status,
                "ordered_days_ago": ordered,
                "estimated_delivery_days_ago": None if cancelled else due,
                "delivered_days_ago": due if status == "delivered" else None,
                "tracking_number": f"TP{rng.randrange(10**9, 10**10)}" if has_shipped else None,
                "items": rows,
            }
        )

    for n, (_, _, _, ordered, delivered, demo_items, _) in enumerate(DEMO, start=1):
        transit = 5 if delivered is None else ordered - delivered
        add(n, ordered, transit, [(p, s, f, 1) for p, s, f in demo_items])

    while len(orders) < N_ORDERS:
        items = []
        for name, category, _, sizes in rng.sample(PRODUCTS, rng.randint(2, 4)):
            final_sale = category in ("outerwear", "footwear", "packs") and rng.random() < 0.15
            quantity = 1 if sizes or rng.random() < 0.8 else 2
            items.append((name, rng.choice(sizes) if sizes else None, final_sale, quantity))
        add(
            # Demo customers keep exactly one order each, so their stories stay unambiguous.
            customer_id=rng.randint(len(DEMO) + 1, N_CUSTOMERS),
            ordered=rng.randrange(HISTORY_DAYS),
            transit=rng.randint(3, 6),
            items=items,
            cancelled=rng.random() < 0.03,
        )
    return orders


def make_returns(rng: random.Random, orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Returns that were already filed, all of them valid under the policy."""
    excluded = {PRODUCT_ID["Camp Fuel Canister"], PRODUCT_ID["Acme Gift Card"]}
    candidates = [
        (o, i)
        for o in orders[len(DEMO) :]
        if o["status"] == "delivered" and o["delivered_days_ago"] >= 3
        for i in o["items"]
        if not i["final_sale"] and i["product_id"] not in excluded
    ]
    rows = []
    for n, (order, item) in enumerate(rng.sample(candidates, N_RETURNS), start=1):
        delivered = order["delivered_days_ago"]
        filed = delivered - rng.randint(1, min(delivered, RETURN_WINDOW_DAYS))
        rows.append(
            {
                "id": n,
                "order_item_id": item["id"],
                "reason": rng.choice(RETURN_REASONS),
                "status": "refunded" if filed > 14 else "requested",
                "refund_cents": refund_cents(item["unit_price_cents"], item["quantity"]),
                "created_days_ago": filed,
            }
        )
    return rows


def generate(out: Path) -> None:
    rng = random.Random(SEED)
    fake = Faker("en_US")
    fake.seed_instance(SEED)

    customers = make_customers(rng, fake)
    orders = make_orders(rng)
    data = {
        "products": [
            {"id": n, "name": name, "category": category, "price_cents": price}
            for n, (name, category, price, _) in enumerate(PRODUCTS, start=1)
        ],
        "customers": customers,
        "orders": orders,
        "returns": make_returns(rng, orders),
        "demo_customers": [
            {
                "name": c["name"],
                "email": c["email"],
                "order_id": o["id"],
                "suggested_question": d[6],
            }
            for c, o, d in zip(customers, orders, DEMO, strict=False)
        ],
    }
    (out / "acme").mkdir(parents=True, exist_ok=True)
    for name, rows in data.items():
        (out / "acme" / f"{name}.json").write_text(json.dumps(rows, indent=1) + "\n")

    help_center = out / "help_center"
    help_center.mkdir(parents=True, exist_ok=True)
    for old in help_center.glob("*.md"):
        old.unlink()
    for slug, (title, body) in ARTICLES.items():
        (help_center / f"{slug}.md").write_text(f"# {title}\n\n{body.strip()}\n")
    print(f"Wrote {len(ARTICLES)} articles and", {k: len(v) for k, v in data.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "samples")
    generate(parser.parse_args().out)
