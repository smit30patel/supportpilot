import pytest
from sqlalchemy import select

from app.acme.models import OrderItem, Return
from app.acme.seed import load_file
from app.config import get_settings

MAYA, JORDAN, PRIYA, SAM = load_file("demo_customers")


def order_of(acme, who):
    r = acme.get(f"/acme/orders/{who['order_id']}", params={"email": who["email"]})
    assert r.status_code == 200
    return r.json()


def file_return(acme, who, item_id, **overrides):
    body = {
        "order_id": who["order_id"],
        "item_id": item_id,
        "reason": "Too small",
        "email": who["email"],
    }
    return acme.post("/acme/returns", json={**body, **overrides})


# ---- API key


@pytest.mark.parametrize("key", ["", "wrong", "test-key-and-more"])
def test_every_route_needs_the_api_key(acme, key):
    headers = {"X-API-Key": key}
    assert acme.get("/acme/orders?email=a@example.com", headers=headers).status_code == 401
    assert acme.get("/acme/orders/AOG-10001?email=a", headers=headers).status_code == 401
    assert acme.get("/acme/policy/returns", headers=headers).status_code == 401
    assert acme.post("/acme/returns", json={}, headers=headers).status_code == 401


def test_no_key_configured_locks_the_api(acme, monkeypatch):
    monkeypatch.setattr(get_settings(), "acme_api_key", "")
    assert acme.get("/acme/policy/returns", headers={"X-API-Key": ""}).status_code == 401


# ---- Orders


def test_get_order(acme):
    order = order_of(acme, MAYA)
    assert order["status"] == "shipped"
    assert order["tracking_number"].startswith("TP")
    assert order["delivered_on"] is None
    assert [i["product"] for i in order["items"]] == [
        "Trailhead Mid Hiking Boots",
        "Merino Hiking Socks",
    ]
    assert order["total_usd"] == 191.0


@pytest.mark.parametrize("typed", ["aog-10002", "10002", "AOG 10002", " #AOG-10002 "])
def test_order_number_is_forgiving(acme, typed):
    r = acme.get(
        f"/acme/orders/{typed.replace('#', '%23')}", params={"email": JORDAN["email"].upper()}
    )
    assert r.status_code == 200
    assert r.json()["order_id"] == "AOG-10002"


def test_someone_elses_order_looks_like_a_missing_order(acme):
    other = acme.get(f"/acme/orders/{MAYA['order_id']}", params={"email": JORDAN["email"]})
    missing = acme.get("/acme/orders/AOG-99999", params={"email": JORDAN["email"]})
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()


def test_list_orders_only_returns_that_customer(acme):
    r = acme.get("/acme/orders", params={"email": JORDAN["email"]})
    assert [o["order_id"] for o in r.json()] == [JORDAN["order_id"]]
    assert acme.get("/acme/orders", params={"email": "nobody@example.com"}).json() == []


def test_email_is_matched_literally(acme):
    # SQL wildcards or injection in the email must not match anything.
    for email in ("%", "%@example.com", "' OR 1=1 --"):
        assert acme.get("/acme/orders", params={"email": email}).json() == []


# ---- Returns


def test_create_return(acme, db):
    jacket = order_of(acme, JORDAN)["items"][0]
    r = file_return(acme, JORDAN, jacket["item_id"])
    assert r.status_code == 201
    body = r.json()
    assert body["return_id"].startswith("RMA-")
    assert body["product"] == "Summit Rain Jacket"
    assert body["refund_usd"] == 142.05  # 149.00 minus the 6.95 label
    assert (body["price_paid_usd"], body["label_fee_usd"]) == (149.0, 6.95)
    assert order_of(acme, JORDAN)["items"][0]["return_status"] == "requested"

    again = file_return(acme, JORDAN, jacket["item_id"])
    assert again.status_code == 422
    assert again.json()["detail"]["code"] == "already_returned"
    assert (
        len(db.scalars(select(Return).where(Return.order_item_id == jacket["item_id"])).all()) == 1
    )


def test_final_sale_is_refused_but_the_other_item_is_fine(acme):
    jacket, hip_pack = order_of(acme, PRIYA)["items"]
    refused = file_return(acme, PRIYA, jacket["item_id"])
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "final_sale"
    assert file_return(acme, PRIYA, hip_pack["item_id"]).status_code == 201


@pytest.mark.parametrize(("who", "code"), [(SAM, "outside_window"), (MAYA, "not_delivered")])
def test_other_policy_refusals(acme, who, code):
    item = order_of(acme, who)["items"][0]
    r = file_return(acme, who, item["item_id"])
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == code


def test_cannot_return_someone_elses_item(acme, db):
    before = len(db.scalars(select(Return)).all())
    jacket = order_of(acme, JORDAN)["items"][0]
    # Wrong email for the order, then a real item id from another customer's order.
    assert file_return(acme, JORDAN, jacket["item_id"], email=MAYA["email"]).status_code == 404
    r = file_return(acme, PRIYA, jacket["item_id"])
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "item_not_found"
    assert len(db.scalars(select(Return)).all()) == before


def test_database_refuses_a_duplicate_return(acme, db, monkeypatch):
    """If two requests race past the policy check, the unique constraint still stops the second."""
    from app.acme import service

    jacket = order_of(acme, JORDAN)["items"][0]
    assert file_return(acme, JORDAN, jacket["item_id"]).status_code == 201
    allowed = service.policy.ReturnDecision(True, "ok", "")
    monkeypatch.setattr(service.policy, "check_return", lambda **_: allowed)
    assert file_return(acme, JORDAN, jacket["item_id"]).status_code == 422


def test_return_policy(acme):
    body = acme.get("/acme/policy/returns").json()
    assert body["window_days"] == 30
    assert body["excluded_categories"] == ["camp_fuel", "gift_cards"]
    assert body["final_sale_returnable"] is False


def test_items_expose_final_sale_flag(acme, db):
    assert db.scalar(select(OrderItem.final_sale).where(OrderItem.id == 5)) is True
    assert [i["final_sale"] for i in order_of(acme, PRIYA)["items"]] == [True, False]
