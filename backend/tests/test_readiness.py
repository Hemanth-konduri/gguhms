from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.db import SessionLocal
from app.deps import audit
from app.models import AuditLog, OtpCode, RefreshToken, now
from app.readiness import check_hosted_url
from app.routers import auth

from .test_security import ADMIN_PASSWORD, AUTH, code, verify


def test_tls_policy():
    url = "postgresql+psycopg://ggu_hostel_api.project:example@aws-1-ap-south-1.pooler.supabase.com:5432/postgres?sslmode=verify-full&sslrootcert=/etc/secrets/supabase.crt&connect_timeout=12"
    assert check_hosted_url(url)
    for bad in (
        url.replace("verify-full", "require"),
        url.replace("ggu_hostel_api", "postgres"),
        url + "&host=elsewhere",
        url.split("?")[0],
    ):
        with pytest.raises(RuntimeError):
            check_hosted_url(bad)


def test_api_authentication_inventory():
    from app.main import app

    public = {
        ("get", "/health"),
        ("get", "/api/v1/sign-in-status"),
        ("post", "/api/v1/auth/otp/request"),
        ("post", "/api/v1/auth/otp/verify"),
        ("post", "/api/v1/auth/refresh"),
        ("post", "/api/v1/auth/logout"),
    }
    paths = app.openapi()["paths"]
    unguarded = {
        (method, path)
        for path, methods in paths.items()
        for method, operation in methods.items()
        if operation.get("security") != [{"HTTPBearer": []}]
    }
    assert unguarded == public


def test_probe(client):
    assert client.get("/health").json() == {"status": "ok"}
    for result in (False, SQLAlchemyError("private failure")):
        with patch("app.main.database_ready", side_effect=[result]):
            res = client.get("/health")
            assert res.status_code == 503 and res.json() == {"status": "unavailable"}


def test_expired_code(client):
    otp = code(client)
    with SessionLocal.begin() as db:
        db.execute(update(OtpCode).values(expires_at=now() - timedelta(seconds=1)))
    assert verify(client, otp).status_code == 401


def test_attempt_lock(client):
    otp = code(client)
    wrong = "999999" if otp != "999999" else "000000"
    for _ in range(settings.otp_max_attempts):
        assert verify(client, wrong).status_code == 401
    assert verify(client, otp).status_code == 429
    assert verify(client, code(client)).status_code == 200


def test_session_revoked_while_waiting(client, admin, monkeypatch):
    original = auth.throttle

    def concurrent_logout(db, *args):
        original(db, *args)
        with SessionLocal.begin() as other:
            other.execute(update(RefreshToken).values(revoked_at=now()))

    monkeypatch.setattr(auth, "throttle", concurrent_logout)
    result = client.post(
        AUTH + "/password",
        headers=admin,
        json={"current_password": ADMIN_PASSWORD, "password": "another-password-2"},
    )
    assert result.status_code == 401, result.text


def test_nested_audit_redaction():
    with SessionLocal.begin() as db:
        audit(
            db,
            None,
            None,
            "test.nested",
            "user",
            after={"items": [{"Authorization": "secret", "otp": "secret", "name": "kept"}]},
        )
        db.flush()
        row = db.scalar(select(AuditLog).where(AuditLog.action == "test.nested"))
        assert row.after == {"items": [{"Authorization": "[redacted]", "otp": "[redacted]", "name": "kept"}]}
