from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import select

from app.core import security
from app.core.config import settings
from app.models import User
from tests.conftest import auth_headers

API = "/api/v1"
PASSWORD = "Passw0rd-test"


def login(client, username, password=PASSWORD):
    return client.post(f"{API}/auth/login", json={"username": username, "password": password})


def test_login_and_me_return_role_and_permissions(client, make_user):
    make_user("ali", "manager")
    r = login(client, "ali")
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["access_token"] and body["refresh_token"]
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    data = me.json()
    assert data["username"] == "ali" and data["role_name"] == "manager"
    assert "price.approve" in data["permissions"] and "user:manage" not in data["permissions"]
    assert "password_hash" not in data


def test_wrong_password_and_unknown_user_get_same_persian_error(client, make_user):
    make_user("ali")
    wrong = login(client, "ali", "bad-password")
    unknown = login(client, "nobody", "bad-password")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["code"] == "invalid_credentials"
    assert "اشتباه" in wrong.json()["message"]


def test_inactive_user_cannot_login_and_old_token_stops_working(client, make_user):
    user = make_user("ali")
    headers = auth_headers(user)
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 200
    user.is_active = False
    assert login(client, "ali").status_code == 403
    r = client.get(f"{API}/auth/me", headers=headers)
    assert r.status_code == 401 and r.json()["code"] == "account_disabled"


def test_refresh_flow_and_token_types_are_not_interchangeable(client, make_user):
    make_user("ali")
    tokens = login(client, "ali").json()
    r = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    new_access = r.json()["access_token"]
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {new_access}"}).status_code == 200
    # access به‌جای refresh و refresh به‌جای access پذیرفته نمی‌شود
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["access_token"]}).status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}).status_code == 401


def test_refresh_rejected_for_deactivated_user(client, make_user):
    user = make_user("ali")
    tokens = login(client, "ali").json()
    user.is_active = False
    r = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


def test_missing_expired_tampered_and_unknown_user_tokens_rejected(client, make_user):
    user = make_user("ali")
    r = client.get(f"{API}/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "unauthorized"
    assert r.headers["www-authenticate"] == "Bearer"

    def forge(secret, exp_delta, sub=None):
        now = datetime.now(timezone.utc)
        payload = {"sub": str(sub or user.id), "type": "access", "iat": now, "exp": now + exp_delta}
        return jwt.encode(payload, secret, algorithm="HS256")

    cases = {
        "token_expired": forge(settings.jwt_secret, timedelta(minutes=-1)),
        "invalid_token": forge("another-secret", timedelta(minutes=5)),
    }
    for code, token in cases.items():
        r = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401 and r.json()["code"] == code
    ghost = security.create_access_token(99999999)
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {ghost}"}).status_code == 401
    r = client.get(f"{API}/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_password_is_stored_as_argon2_hash(seeded, make_user):
    make_user("ali")
    stored = seeded.scalar(select(User.password_hash).where(User.username == "ali"))
    assert stored.startswith("$argon2") and PASSWORD not in stored
    assert security.verify_password(PASSWORD, stored)
    assert not security.verify_password("wrong", stored)


def test_login_validation_errors_are_persian(client):
    r = client.post(f"{API}/auth/login", json={"username": "ali"})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert body["details"][0]["field"] == "password" and "الزامی" in body["details"][0]["message"]
