import pytest
from sqlalchemy import func, select

from app.main import app
from app.models import AuditLog, User
from tests.conftest import auth_headers

API = "/api/v1"
PUBLIC = {"/api/v1/health", "/api/v1/auth/login", "/api/v1/auth/refresh"}
NON_ADMIN_ROLES = ["manager", "sales", "warehouse", "production", "quality", "accountant"]


def test_every_protected_endpoint_requires_a_token(client):
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if path in PUBLIC:
            continue
        url = path.replace("{user_id}", "1").replace("{role_id}", "1")
        for method in methods:
            r = client.request(method.upper(), url)
            assert r.status_code == 401, f"{method.upper()} {path} بدون توکن باز است"
            assert r.json()["code"] == "unauthorized"
            checked += 1
    assert checked >= 10


@pytest.mark.parametrize("role", NON_ADMIN_ROLES)
def test_non_admin_roles_get_403_on_user_and_role_management(client, make_user, role):
    user = make_user("u_" + role, role)
    h = auth_headers(user)
    for method, url, body in [
        ("GET", "/users", None),
        ("POST", "/users", {"username": "hacker", "password": "Passw0rd-test", "role_id": 1}),
        ("GET", "/users/1", None),
        ("PATCH", "/users/1", {"is_active": False}),
        ("DELETE", "/users/1", None),
        ("GET", "/roles", None),
        ("POST", "/roles", {"name": "evil", "permissions": []}),
        ("PATCH", "/roles/1", {"description": "x"}),
        ("DELETE", "/roles/1", None),
        ("GET", "/permissions", None),
    ]:
        r = client.request(method, API + url, headers=h, json=body)
        assert r.status_code == 403, f"{role} {method} {url}"
        assert r.json()["code"] == "forbidden" and "اجازه" in r.json()["message"]


def test_forbidden_call_changes_nothing(client, seeded, make_user):
    sales = make_user("seller", "sales")
    users_before = seeded.scalar(select(func.count()).select_from(User))
    audit_before = seeded.scalar(select(func.count()).select_from(AuditLog))
    r = client.post(
        f"{API}/users", headers=auth_headers(sales),
        json={"username": "hacker", "password": "Passw0rd-test", "role_id": sales.role_id},
    )
    assert r.status_code == 403
    assert seeded.scalar(select(func.count()).select_from(User)) == users_before
    assert seeded.scalar(select(func.count()).select_from(AuditLog)) == audit_before


@pytest.mark.parametrize(
    "role,expected",
    [("admin", 200), ("manager", 200), ("sales", 403), ("warehouse", 403),
     ("production", 403), ("quality", 403), ("accountant", 403)],
)
def test_audit_endpoint_only_for_admin_and_manager(client, make_user, role, expected):
    user = make_user("u_" + role, role)
    assert client.get(f"{API}/audit", headers=auth_headers(user)).status_code == expected


def test_permission_mapping_is_read_from_database_on_every_request(client, make_user):
    boss = make_user("boss", "admin")
    manager = make_user("mgr", "manager")
    assert client.get(f"{API}/audit", headers=auth_headers(manager)).status_code == 200

    role = next(r for r in client.get(f"{API}/roles", headers=auth_headers(boss)).json() if r["name"] == "manager")
    remaining = [c for c in role["permissions"] if c != "audit:read"]
    r = client.patch(f"{API}/roles/{role['id']}", headers=auth_headers(boss), json={"permissions": remaining})
    assert r.status_code == 200
    # همان توکن قبلی، بدون ورود دوباره، دیگر دسترسی ندارد
    assert client.get(f"{API}/audit", headers=auth_headers(manager)).status_code == 403
