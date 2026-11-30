from sqlalchemy import select

from app.models import AuditLog, Role
from tests.conftest import auth_headers

API = "/api/v1"


def audit_rows(db):
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == "role").order_by(AuditLog.id)))


def by_name(client, headers, name):
    return next(r for r in client.get(f"{API}/roles", headers=headers).json() if r["name"] == name)


def test_list_roles_and_permissions(client, make_user):
    h = auth_headers(make_user("boss", "admin"))
    roles = {r["name"]: r for r in client.get(f"{API}/roles", headers=h).json()}
    assert {"admin", "manager", "sales", "warehouse", "production", "quality", "accountant"} <= set(roles)
    assert roles["admin"]["is_system"] is True and "price.approve" in roles["manager"]["permissions"]
    codes = [p["code"] for p in client.get(f"{API}/permissions", headers=h).json()]
    assert "order:read" in codes and "finance.close_period" in codes


def test_create_update_delete_role_with_audit(client, seeded, make_user):
    admin = make_user("boss", "admin")
    h = auth_headers(admin)
    r = client.post(
        f"{API}/roles", headers=h,
        json={"name": "supervisor", "description": "سرپرست", "permissions": ["order:read", "stock:read"]},
    )
    assert r.status_code == 201
    role = r.json()
    assert role["permissions"] == ["order:read", "stock:read"] and role["is_system"] is False

    r = client.patch(f"{API}/roles/{role['id']}", headers=h, json={"permissions": ["order:read", "report:sales"]})
    assert r.status_code == 200 and r.json()["permissions"] == ["order:read", "report:sales"]

    assert client.delete(f"{API}/roles/{role['id']}", headers=h).status_code == 204
    assert seeded.get(Role, role["id"]) is None

    create, update, delete = audit_rows(seeded)
    assert (create.action, update.action, delete.action) == ("role.create", "role.update", "role.delete")
    assert create.before is None and create.after["permissions"] == ["order:read", "stock:read"]
    assert update.before["permissions"] == ["order:read", "stock:read"]
    assert update.after["permissions"] == ["order:read", "report:sales"]
    assert delete.after is None and delete.before["name"] == "supervisor"
    assert all(a.user_id == admin.id and a.entity_id == role["id"] for a in (create, update, delete))


def test_role_validation_and_conflicts(client, seeded, make_user):
    h = auth_headers(make_user("boss", "admin"))
    r = client.post(f"{API}/roles", headers=h, json={"name": "sales", "permissions": []})
    assert r.status_code == 409 and r.json()["code"] == "role_name_taken"
    r = client.post(f"{API}/roles", headers=h, json={"name": "x1", "permissions": ["no:such"]})
    assert r.status_code == 422 and r.json()["code"] == "unknown_permission"
    r = client.post(f"{API}/roles", headers=h, json={"name": "Bad Name", "permissions": []})
    assert r.status_code == 422 and r.json()["code"] == "validation_error"
    assert client.get(f"{API}/roles/999999", headers=h).status_code == 404
    assert audit_rows(seeded) == []


def test_admin_and_system_roles_are_protected(client, seeded, make_user):
    h = auth_headers(make_user("boss", "admin"))
    admin_role = by_name(client, h, "admin")
    manager_role = by_name(client, h, "manager")
    for r in (
        client.patch(f"{API}/roles/{admin_role['id']}", headers=h, json={"permissions": []}),
        client.delete(f"{API}/roles/{admin_role['id']}", headers=h),
        client.delete(f"{API}/roles/{manager_role['id']}", headers=h),
        client.patch(f"{API}/roles/{manager_role['id']}", headers=h, json={"name": "boss2"}),
    ):
        assert r.status_code == 409 and r.json()["code"] == "role_protected"
    assert audit_rows(seeded) == []


def test_role_in_use_cannot_be_deleted(client, seeded, make_user):
    h = auth_headers(make_user("boss", "admin"))
    custom = client.post(f"{API}/roles", headers=h, json={"name": "temp_role", "permissions": []}).json()
    client.post(
        f"{API}/users", headers=h,
        json={"username": "tempuser", "password": "Another-pass-1", "role_id": custom["id"]},
    )
    r = client.delete(f"{API}/roles/{custom['id']}", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "role_in_use"
    assert seeded.get(Role, custom["id"]) is not None
