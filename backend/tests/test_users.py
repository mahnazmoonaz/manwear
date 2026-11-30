from sqlalchemy import func, select

from app.models import AuditLog, User
from tests.conftest import auth_headers

API = "/api/v1"
PASSWORD = "Passw0rd-test"


def audit_rows(db, entity="user"):
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == entity).order_by(AuditLog.id)))


def new_user_body(role_id, username="newbie", **extra):
    return {"username": username, "password": "Another-pass-1", "full_name": "کاربر جدید", "role_id": role_id, **extra}


def test_create_user_is_audited_without_password(client, seeded, make_user):
    admin = make_user("boss", "admin")
    role_id = make_user("tmp", "sales").role_id
    r = client.post(f"{API}/users", headers=auth_headers(admin), json=new_user_body(role_id))
    assert r.status_code == 201
    body = r.json()
    assert body["username"] == "newbie" and body["role_name"] == "sales" and body["is_active"] is True
    assert "password" not in body and "password_hash" not in body

    (row,) = audit_rows(seeded)
    assert (row.action, row.entity, row.entity_id, row.result) == ("user.create", "user", body["id"], "success")
    assert row.user_id == admin.id and row.before is None
    assert row.after["username"] == "newbie" and row.after["role_id"] == role_id
    assert "password_hash" not in row.after
    # created_by ثبت شده و کاربر جدید می‌تواند وارد شود
    assert seeded.get(User, body["id"]).created_by == admin.id
    ok = client.post(f"{API}/auth/login", json={"username": "newbie", "password": "Another-pass-1"})
    assert ok.status_code == 200


def test_update_user_records_before_and_after(client, seeded, make_user):
    admin = make_user("boss", "admin")
    target = make_user("worker", "sales")
    manager_role = make_user("tmp", "manager").role_id
    r = client.patch(
        f"{API}/users/{target.id}", headers=auth_headers(admin),
        json={"role_id": manager_role, "full_name": "نام تازه"},
    )
    assert r.status_code == 200 and r.json()["role_name"] == "manager"
    (row,) = audit_rows(seeded)
    assert row.action == "user.update" and row.entity_id == target.id
    assert row.before["role_id"] != row.after["role_id"] == manager_role
    assert row.before["full_name"] == "worker" and row.after["full_name"] == "نام تازه"


def test_password_change_is_audited_but_never_stored_in_log(client, seeded, make_user):
    admin = make_user("boss", "admin")
    target = make_user("worker", "sales")
    old_hash = target.password_hash
    r = client.patch(f"{API}/users/{target.id}", headers=auth_headers(admin), json={"password": "Brand-new-pass-9"})
    assert r.status_code == 200
    seeded.refresh(target)
    assert target.password_hash != old_hash
    (row,) = audit_rows(seeded)
    assert row.after["password_changed"] is True
    assert "password_hash" not in row.before and "password_hash" not in row.after
    assert "Brand-new-pass-9" not in str(row.after) and old_hash not in str(row.before)
    assert client.post(f"{API}/auth/login", json={"username": "worker", "password": "Brand-new-pass-9"}).status_code == 200
    assert client.post(f"{API}/auth/login", json={"username": "worker", "password": PASSWORD}).status_code == 401


def test_noop_update_writes_no_audit(client, seeded, make_user):
    admin = make_user("boss", "admin")
    target = make_user("worker", "sales")
    r = client.patch(f"{API}/users/{target.id}", headers=auth_headers(admin), json={"is_active": True})
    assert r.status_code == 200
    assert audit_rows(seeded) == []


def test_delete_is_soft_deactivation_and_audited(client, seeded, make_user):
    admin = make_user("boss", "admin")
    target = make_user("worker", "sales")
    r = client.delete(f"{API}/users/{target.id}", headers=auth_headers(admin))
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert seeded.get(User, target.id) is not None  # رکورد پاک نشده
    (row,) = audit_rows(seeded)
    assert row.action == "user.deactivate"
    assert row.before["is_active"] is True and row.after["is_active"] is False
    assert client.post(f"{API}/auth/login", json={"username": "worker", "password": PASSWORD}).status_code == 403
    # فعال‌سازی مجدد
    r = client.patch(f"{API}/users/{target.id}", headers=auth_headers(admin), json={"is_active": True})
    assert r.json()["is_active"] is True
    assert [a.action for a in audit_rows(seeded)] == ["user.deactivate", "user.update"]


def test_list_and_get_users(client, make_user):
    admin = make_user("boss", "admin")
    other = make_user("worker", "sales")
    h = auth_headers(admin)
    names = [u["username"] for u in client.get(f"{API}/users", headers=h).json()]
    assert names == ["boss", "worker"]
    assert client.get(f"{API}/users/{other.id}", headers=h).json()["username"] == "worker"
    r = client.get(f"{API}/users/999999", headers=h)
    assert r.status_code == 404 and r.json()["code"] == "user_not_found"


def test_validation_and_conflicts_leave_no_trace(client, seeded, make_user):
    admin = make_user("boss", "admin")
    h = auth_headers(admin)
    role_id = admin.role_id
    count = seeded.scalar(select(func.count()).select_from(User))

    r = client.post(f"{API}/users", headers=h, json=new_user_body(role_id, username="boss"))
    assert r.status_code == 409 and r.json()["code"] == "username_taken"
    r = client.post(f"{API}/users", headers=h, json=new_user_body(role_id, password="short"))
    assert r.status_code == 422 and r.json()["code"] == "validation_error"
    r = client.post(f"{API}/users", headers=h, json=new_user_body(999999))
    assert r.status_code == 422 and r.json()["code"] == "role_not_found"
    r = client.post(f"{API}/users", headers=h, json=new_user_body(role_id, is_admin=True))
    assert r.status_code == 422  # فیلد ناشناخته
    r = client.patch(f"{API}/users/{admin.id}", headers=h, json={"role_id": None})
    assert r.status_code == 422

    assert seeded.scalar(select(func.count()).select_from(User)) == count
    assert audit_rows(seeded) == []


def test_last_active_admin_cannot_be_disabled_or_demoted(client, seeded, make_user):
    admin = make_user("boss", "admin")
    sales_role = make_user("tmp", "sales").role_id
    h = auth_headers(admin)
    for call in (
        lambda: client.delete(f"{API}/users/{admin.id}", headers=h),
        lambda: client.patch(f"{API}/users/{admin.id}", headers=h, json={"role_id": sales_role}),
    ):
        r = call()
        assert r.status_code == 409 and r.json()["code"] == "last_admin"
    assert audit_rows(seeded) == []

    # با وجود admin دوم، غیرفعال‌سازی مجاز است
    second = make_user("boss2", "admin")
    assert client.delete(f"{API}/users/{second.id}", headers=h).status_code == 200
