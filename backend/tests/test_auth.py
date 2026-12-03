from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models import User
from tests.conftest import PASSWORD


def login(client, email, password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_register_then_login(client, make_tenant):
    make_tenant("a@example.com", "Alpha")
    response = login(client, "A@Example.com")  # email is case-insensitive
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["organizations"][0]["role"] == "owner"
    assert "password" not in str(me)


def test_password_is_hashed(make_tenant):
    make_tenant("a@example.com")
    with Session(get_engine()) as db:
        stored = db.scalar(select(User.password_hash))
    assert stored != PASSWORD and stored.startswith("$2")


def test_duplicate_email_rejected(client, make_tenant):
    make_tenant("a@example.com")
    response = client.post("/api/v1/auth/register", json={
        "email": "A@example.com", "password": PASSWORD,
        "full_name": "X", "organization_name": "Y"})
    assert response.status_code == 409


def test_weak_or_oversized_password_rejected(client):
    for password in ("short", "x" * 73, "é" * 40):
        response = client.post("/api/v1/auth/register", json={
            "email": "a@example.com", "password": password,
            "full_name": "X", "organization_name": "Y"})
        assert response.status_code == 422, password


def test_wrong_password_and_unknown_email_look_identical(client, make_tenant):
    make_tenant("a@example.com")
    wrong = login(client, "a@example.com", "wrong-password-1")
    unknown = login(client, "nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_is_rate_limited(client, make_tenant):
    make_tenant("a@example.com")
    for _ in range(5):
        assert login(client, "a@example.com", "wrong-password-1").status_code == 401
    assert login(client, "a@example.com").status_code == 429


def test_missing_forged_and_expired_tokens_rejected(client, make_tenant):
    tenant = make_tenant("a@example.com")
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    forged = jwt.encode({"sub": tenant.user_id, "exp": future},
                        "attacker-key-attacker-key-attacker-key", algorithm="HS256")
    expired = jwt.encode(
        {"sub": tenant.user_id, "exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
        "test-only-secret-key-not-for-production-use", algorithm="HS256")
    assert client.get("/api/v1/auth/me").status_code == 401
    for token in ("garbage", forged, expired):
        response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
