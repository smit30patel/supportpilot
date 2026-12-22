"""Checks on the generated company data and on loading it."""

import re
from datetime import date, timedelta
from pathlib import Path

from generate_acme import generate
from sqlalchemy import func, select

from app.acme.models import Customer, Order, OrderItem, Product, Return
from app.acme.policy import check_return
from app.acme.seed import is_stale, load_file, seed

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
TODAY = date(2026, 12, 22)


def test_generator_is_reproducible(tmp_path):
    """Running it again gives exactly the committed files."""
    generate(tmp_path)
    fresh = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*.*")}
    committed = {
        p.relative_to(SAMPLES): p.read_bytes()
        for folder in ("acme", "help_center")
        for p in (SAMPLES / folder).iterdir()
    }
    assert fresh == committed


def test_expected_sizes(db):
    counts = seed(db, TODAY)
    assert counts["customers"] == 150
    assert counts["products"] == 25
    assert counts["orders"] == 400
    assert counts["returns"] == 30
    per_order = db.execute(select(func.count()).select_from(OrderItem).group_by(OrderItem.order_id))
    assert {n for (n,) in per_order} == {2, 3, 4}
    assert db.scalar(select(func.count()).where(OrderItem.final_sale)) > 50
    assert len(list((SAMPLES / "help_center").glob("*.md"))) == 40


def test_only_reserved_email_addresses():
    emails = [c["email"] for c in load_file("customers")]
    assert len(set(emails)) == 150
    assert all(re.fullmatch(r"[a-z.\-]+@example\.com", e) for e in emails)


def test_orders_make_sense(db):
    seed(db, TODAY)
    for o in db.scalars(select(Order)):
        assert TODAY - timedelta(days=120) < o.ordered_on <= TODAY
        assert (o.status == "delivered") == (o.delivered_on is not None)
        assert (o.status in ("shipped", "delivered")) == (o.tracking_number is not None)
        if o.delivered_on:
            assert o.ordered_on < o.delivered_on <= TODAY
        elif o.status != "cancelled":
            assert o.estimated_delivery_on > TODAY


def test_filed_returns_followed_the_policy(db):
    seed(db, TODAY)
    for r in db.scalars(select(Return)):
        filed_on = r.created_at.date()
        assert filed_on <= TODAY
        assert check_return(
            order_status=r.item.order.status,
            delivered_on=r.item.order.delivered_on,
            category=r.item.product.category,
            final_sale=r.item.final_sale,
            already_returned=False,
            today=filed_on,
        ).allowed


def test_reseeding_moves_dates_and_clears_visitor_returns(db):
    assert is_stale(db, TODAY)
    seed(db, TODAY)
    assert not is_stale(db, TODAY)
    before = db.get(Order, "AOG-10002").delivered_on
    db.add(Return(order_item_id=3, reason="visitor", refund_cents=1))
    db.commit()

    later = TODAY + timedelta(days=60)
    assert is_stale(db, later)
    seed(db, later)
    db.expire_all()
    assert db.get(Order, "AOG-10002").delivered_on == before + timedelta(days=60)
    assert db.scalar(select(func.count()).select_from(Return)) == 30
    assert db.scalar(select(func.count()).select_from(Customer)) == 150
    assert db.scalar(select(func.count()).select_from(Product)) == 25


def test_articles_have_a_title_and_no_unfilled_placeholders():
    for path in (SAMPLES / "help_center").glob("*.md"):
        text = path.read_text()
        assert text.startswith("# "), path.name
        assert not re.search(r"[{}]", text), path.name
