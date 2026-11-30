from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select, text

from app.models import AuditLog, Material
from app.services import audit
from tests.conftest import auth_headers

API = "/api/v1"
T0 = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


def add(db, minutes, entity, user_id=None, action="x"):
    row = AuditLog(
        user_id=user_id, at=T0 + timedelta(minutes=minutes), action=action,
        entity=entity, entity_id=minutes, result="success",
    )
    db.add(row)
    db.flush()
    return row


def get(client, viewer, **params):
    r = client.get(f"{API}/audit", headers=auth_headers(viewer), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_filters_by_entity_user_and_date_range(client, seeded, make_user):
    admin = make_user("boss", "admin")
    other = make_user("other", "manager")
    add(seeded, 0, "order", admin.id)
    add(seeded, 10, "order", other.id)
    add(seeded, 20, "material", admin.id)
    add(seeded, 30, "order", admin.id)

    assert get(client, admin, entity="order")["total"] == 3
    assert get(client, admin, entity="material")["total"] == 1
    by_user = get(client, admin, entity="order", user=other.id)
    assert by_user["total"] == 1 and by_user["items"][0]["user_id"] == other.id

    start, end = (T0 + timedelta(minutes=5)).isoformat(), (T0 + timedelta(minutes=25)).isoformat()
    window = get(client, admin, entity="order", **{"from": start, "to": end})
    assert [i["entity_id"] for i in window["items"]] == [10]
    both = get(client, admin, **{"from": start, "to": end})
    assert sorted(i["entity_id"] for i in both["items"]) == [10, 20]


def test_order_is_newest_first_and_pagination_works(client, seeded, make_user):
    admin = make_user("boss", "admin")
    for m in range(5):
        add(seeded, m, "order", admin.id)
    page1 = get(client, admin, entity="order", limit=2, offset=0)
    page2 = get(client, admin, entity="order", limit=2, offset=2)
    assert page1["total"] == 5 and page1["limit"] == 2
    assert [i["entity_id"] for i in page1["items"]] == [4, 3]
    assert [i["entity_id"] for i in page2["items"]] == [2, 1]


def test_invalid_query_parameters_are_rejected(client, make_user):
    h = auth_headers(make_user("boss", "admin"))
    r = client.get(f"{API}/audit", headers=h, params={"from": "2026-05-02T00:00:00Z", "to": "2026-05-01T00:00:00Z"})
    assert r.status_code == 422 and r.json()["code"] == "invalid_range"
    r = client.get(f"{API}/audit", headers=h, params={"from": "not-a-date"})
    assert r.status_code == 422 and r.json()["code"] == "validation_error"
    assert client.get(f"{API}/audit", headers=h, params={"limit": 0}).status_code == 422
    assert client.get(f"{API}/audit", headers=h, params={"limit": 500}).status_code == 422


def test_audit_endpoint_has_no_write_methods(client, make_user):
    h = auth_headers(make_user("boss", "admin"))
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert client.request(method, f"{API}/audit", headers=h).status_code == 405


def test_record_stores_json_safe_before_after_and_hides_sensitive_fields(seeded, make_user):
    user = make_user("boss", "admin")
    material = Material(name="پارچه", unit="متر", min_stock=Decimal("2.500"))
    seeded.add(material)
    seeded.flush()
    snap = audit.snapshot(material)
    assert snap["min_stock"] == "2.500" and isinstance(snap["created_at"], str)
    assert "password_hash" not in audit.snapshot(user)

    entry = audit.record(
        seeded, user_id=user.id, action="material.update", entity="material",
        entity_id=material.id, before=snap, after={**snap, "min_stock": "3.000"}, ip="10.0.0.5",
    )
    stored = seeded.scalar(select(AuditLog).where(AuditLog.id == entry.id))
    assert stored.before["min_stock"] == "2.500" and stored.after["min_stock"] == "3.000"
    assert stored.result == "success" and stored.ip == "10.0.0.5"
    # before=None در دیتابیس NULL است نه JSON null
    entry2 = audit.record(seeded, user_id=user.id, action="a", entity="material", after={"k": 1})
    assert seeded.execute(text("SELECT before IS NULL FROM audit_log WHERE id=:i"), {"i": entry2.id}).scalar() is True
