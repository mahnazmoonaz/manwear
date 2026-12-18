"""بررسی امنیتی (مرحله ۴.۱): مجوز همهٔ endpointها، rate limit ورود، هدرها، CORS و تنظیمات production."""
import re

import pytest
from fastapi.testclient import TestClient

from app.core import ratelimit
from app.core.config import Settings, settings
from app.main import app, create_app
from app.models import Role
from tests.conftest import auth_headers

API = "/api/v1"
PUBLIC = {("GET", "/api/v1/health"), ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/refresh")}
AUTH_ONLY = {("GET", "/api/v1/auth/me")}  # هر کاربر واردشده؛ فقط اطلاعات خودش


def all_routes():
    """همهٔ (method, path) های API از روی schema (مستقل از نحوهٔ ثبت routerها در نسخهٔ FastAPI)."""
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            yield method.upper(), path


def call(client, method, path, headers=None):
    url = re.sub(r"\{[^}]+\}", "1", path)
    kwargs = {"json": {}} if method in ("POST", "PATCH", "PUT") else {}
    return client.request(method, url, headers=headers or {}, **kwargs)


def test_route_inventory_is_not_empty():
    routes = list(all_routes())
    assert len(routes) > 100
    assert PUBLIC <= set(routes)


def test_every_endpoint_requires_authentication(client):
    open_routes = [
        (m, p) for m, p in all_routes()
        if (m, p) not in PUBLIC and call(client, m, p).status_code != 401
    ]
    assert open_routes == [], f"endpoint بدون احراز هویت: {open_routes}"


def test_every_endpoint_enforces_a_permission(client, seeded, make_user):
    """کاربری با نقشی بدون هیچ مجوز، به هیچ endpoint محافظت‌شده‌ای دسترسی ندارد (به‌جز /auth/me)."""
    from app.models import User
    from app.core import security

    role = Role(name="empty_role", description="بدون مجوز")
    seeded.add(role)
    seeded.flush()
    user = User(username="nobody", password_hash=security.hash_password("Passw0rd-test"), role_id=role.id, is_active=True)
    seeded.add(user)
    seeded.flush()
    headers = auth_headers(user)
    unprotected = [
        (m, p) for m, p in all_routes()
        if (m, p) not in PUBLIC | AUTH_ONLY and call(client, m, p, headers).status_code != 403
    ]
    assert unprotected == [], f"endpoint بدون کنترل مجوز: {unprotected}"
    assert call(client, "GET", "/api/v1/auth/me", headers).status_code == 200


# ---------- rate limit ورود ----------

def login(client, username, password, ip=None):
    headers = {"X-Real-IP": ip} if ip else {}
    return client.post(f"{API}/auth/login", json={"username": username, "password": password}, headers=headers)


def test_login_locks_username_after_repeated_failures_even_with_right_password(client, make_user):
    make_user("lockme", "sales")
    for _ in range(settings.login_max_attempts_user):
        assert login(client, "lockme", "wrong-pass-1").status_code == 401
    r = login(client, "lockme", "Passw0rd-test")
    assert r.status_code == 429 and r.json()["code"] == "too_many_attempts"
    assert "دقیقه" in r.json()["message"] and int(r.headers["Retry-After"]) > 0
    # کاربر دیگر تحت تأثیر نیست
    make_user("other", "sales")
    assert login(client, "other", "Passw0rd-test").status_code == 200


def test_successful_login_resets_username_counter(client, make_user):
    make_user("resetme", "sales")
    for _ in range(settings.login_max_attempts_user - 1):
        login(client, "resetme", "wrong-pass-1")
    assert login(client, "resetme", "Passw0rd-test").status_code == 200
    for _ in range(settings.login_max_attempts_user - 1):
        assert login(client, "resetme", "wrong-pass-1").status_code == 401
    assert login(client, "resetme", "Passw0rd-test").status_code == 200


def test_unknown_usernames_are_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy", True)
    for i in range(settings.login_max_attempts_ip):
        assert login(client, f"ghost{i}", "wrong-pass-1", ip="203.0.113.9").status_code == 401
    assert login(client, "ghost-new", "wrong-pass-1", ip="203.0.113.9").status_code == 429
    assert login(client, "ghost-new", "wrong-pass-1", ip="203.0.113.77").status_code == 401  # IP دیگر


def test_limiter_window_expires():
    now = [0.0]
    lim = ratelimit.LoginLimiter(clock=lambda: now[0])
    keys = [("user:a", 2)]
    lim.record_failure(["user:a"])
    lim.record_failure(["user:a"])
    assert lim.retry_after(keys, 900) == 900
    now[0] = 899
    assert lim.retry_after(keys, 900) == 1
    now[0] = 901
    assert lim.retry_after(keys, 900) == 0


def test_x_real_ip_ignored_unless_proxy_trusted(client, make_user, monkeypatch):
    make_user("spoof", "sales")
    monkeypatch.setattr(settings, "trust_proxy", False)
    for i in range(settings.login_max_attempts_ip):
        login(client, f"ghost{i}", "wrong-pass-1", ip=f"198.51.100.{i}")  # هدر جعلی؛ همه یک IP واقعی حساب می‌شوند
    assert login(client, "ghost-x", "wrong-pass-1", ip="198.51.100.250").status_code == 429


# ---------- هدرها، CORS، production ----------

def test_security_headers_on_every_response(client):
    for r in (client.get(f"{API}/health"), client.get(f"{API}/customers")):  # موفق و 401
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["cache-control"] == "no-store"


def test_cors_is_off_by_default_and_limited_when_configured():
    plain = TestClient(create_app(Settings(cors_origins="")))
    r = plain.options(f"{API}/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers

    limited = TestClient(create_app(Settings(cors_origins="https://app.example.ir/")))
    ok = limited.options(f"{API}/health", headers={"Origin": "https://app.example.ir", "Access-Control-Request-Method": "GET"})
    assert ok.headers["access-control-allow-origin"] == "https://app.example.ir"
    bad = limited.options(f"{API}/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_production_refuses_weak_secrets_and_hides_docs():
    strong = "x" * 40
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        create_app(Settings(app_env="production", jwt_secret="CHANGE_ME", database_url="postgresql+psycopg://u:good@db/x"))
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        create_app(Settings(app_env="production", jwt_secret="short", database_url="postgresql+psycopg://u:good@db/x"))
    with pytest.raises(RuntimeError, match="دیتابیس"):
        create_app(Settings(app_env="production", jwt_secret=strong, database_url="postgresql+psycopg://manwear:CHANGE_ME@db/x"))
    with pytest.raises(RuntimeError, match="CORS"):
        create_app(Settings(app_env="production", jwt_secret=strong, database_url="postgresql+psycopg://u:good@db/x", cors_origins="*"))
    prod = TestClient(create_app(Settings(app_env="production", jwt_secret=strong, database_url="postgresql+psycopg://u:good@db/x")))
    assert prod.get("/docs").status_code == 404 and prod.get("/openapi.json").status_code == 404
    assert prod.get(f"{API}/health").status_code == 200
    dev = TestClient(create_app(Settings(app_env="development")))
    assert dev.get("/openapi.json").status_code == 200


def test_unhandled_error_does_not_leak_details():
    broken = create_app(Settings())

    @broken.get("/boom")
    def boom():
        raise ValueError("secret-password-123")

    r = TestClient(broken, raise_server_exceptions=False).get("/boom")
    assert r.status_code == 500 and "secret" not in r.text and r.json()["code"] == "internal_error"
