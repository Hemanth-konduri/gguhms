from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from app import main
from app.cli import purge_transient
from app.db import SessionLocal
from app.deps import audit
from app.models import AuditLog, Device, LocationChallenge, RefreshToken, now
from app.routers import hostels

from .conftest import Phone, cleanup_engine, student_login
from .test_security import production


def test_revocation_rolls_back_pending_write(client, admin, monkeypatch):
    def revoke(db, *args, **kwargs):
        audit(db, *args, **kwargs)
        with SessionLocal.begin() as other:
            other.execute(
                update(RefreshToken)
                .where(RefreshToken.id == db.info["auth_session"])
                .values(revoked_at=now())
            )

    monkeypatch.setattr(hostels, "audit", revoke)
    response = client.post(
        "/api/v1/hostels", headers=admin, json={"code": "BH1", "name": "Hostel 1", "category": "boys"}
    )
    assert response.status_code == 401
    with SessionLocal() as db:
        assert not db.scalar(select(hostels.Hostel))
        assert not db.scalar(select(AuditLog).where(AuditLog.entity == "hostel"))


def test_cleanup_preserves_live_data(client, world):
    assert student_login(client, "21CS001", Phone("cleanup")).status_code == 200
    uid = UUID(world["student"]["id"])
    with SessionLocal.begin() as db:
        db.add(
            LocationChallenge(
                student_id=uid,
                device_id=db.scalar(select(Device.id)),
                hostel_id=UUID(world["a"]["id"]),
                nonce=uuid4(),
                version=1,
                issued_at=now(),
            )
        )
    purge_transient()
    with SessionLocal.begin() as db:
        db.get(LocationChallenge, uid).issued_at = now() - timedelta(minutes=2)
    purge_transient()
    with SessionLocal() as db:
        assert db.get(LocationChallenge, uid) is None
        assert db.scalar(select(RefreshToken).where(RefreshToken.user_id == uid))
        assert db.scalar(select(AuditLog))


def test_private_audit_fields():
    fields = ("Set-Cookie", "roll_number", "device_uid", "token", "old_code", "bssids", "polygon", "model")
    with SessionLocal.begin() as db:
        audit(db, None, None, "test.privacy", "user", after={"items": [{k: "private" for k in fields}]})
        db.flush()
        row = db.scalar(select(AuditLog).where(AuditLog.action == "test.privacy"))
        assert row.after["items"][0] == dict.fromkeys(fields, "[redacted]")


def test_early_errors_are_private(client):
    response = client.post("/api/v1/auth/otp/request", content=b"a" * 65537)
    assert response.status_code == 413
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_exact_origins():
    settings = production()
    for value in ["https://@admin.test.edu", "https://bad origin.test.edu", "https://admin.test.edu\\"]:
        settings.cors_origins = [value]
        with pytest.raises(RuntimeError):
            settings.validate()


def test_roster_search_is_literal(client, world):
    for term in ("%", "_"):
        assert client.get("/api/v1/students", headers=world["wa"], params={"q": term}).json()["total"] == 0


@pytest.mark.parametrize(
    "grant",
    [
        "DELETE ON attendance_records",
        "UPDATE (student_id) ON roll_members",
        "UPDATE (reason) ON attendance_corrections",
        "UPDATE (recipient_id) ON absence_mail",
    ],
)
def test_production_refuses_overprivileged_role(monkeypatch, grant):
    monkeypatch.setattr(main.settings, "environment", "production")
    with cleanup_engine.connect() as owner:
        owner.execute(text(f"GRANT {grant} TO hostel_runtime"))
        owner.execute(text("SET LOCAL ROLE hostel_runtime"))
        monkeypatch.setattr(main, "engine", SimpleNamespace(connect=lambda: nullcontext(owner)))
        with pytest.raises(RuntimeError, match="restricted application"):
            with TestClient(main.app):
                pass
