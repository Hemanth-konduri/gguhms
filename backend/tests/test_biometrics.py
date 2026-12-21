"""Phase 3.1 tests: biometric privacy policy, feature flag, append-only consent and RBAC."""

from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal

from .conftest import Phone, student_login

API = "/api/v1/biometrics"


def test_biometrics_disabled_by_default(client, world, monkeypatch):
    monkeypatch.setattr(settings, "biometrics_enabled", False)
    login = student_login(client, "21CS001", Phone("bio-phone")).json()
    student = {"Authorization": "Bearer " + login["access_token"]}

    policy = client.get(API + "/policy", headers=student)
    assert policy.status_code == 200
    assert policy.json()["biometrics_enabled"] is False
    assert policy.json()["manual_fallback_available"] is True

    # Granting consent is strictly blocked while biometrics are disabled
    denied = client.post(
        API + "/consent",
        headers=student,
        json={"decision": "granted", "consent_version": settings.biometric_consent_version},
    )
    assert denied.status_code == 403
    assert denied.json()["detail"]["code"] == "BIOMETRICS_DISABLED"

    # Withdrawing is always permitted even when biometrics are disabled
    withdrawn = client.post(
        API + "/consent",
        headers=student,
        json={"decision": "withdrawn", "consent_version": "0.1"},
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["consent_status"] == "withdrawn"


def test_consent_version_grant_withdraw_and_rbac(client, world, admin, monkeypatch):
    monkeypatch.setattr(settings, "biometrics_enabled", True)
    monkeypatch.setattr(settings, "biometric_consent_version", "2.0")
    sid = world["student"]["id"]
    login = student_login(client, "21CS001", Phone("bio-phone-2")).json()
    student = {"Authorization": "Bearer " + login["access_token"]}

    # Stale version rejected
    stale = client.post(
        API + "/consent",
        headers=student,
        json={"decision": "granted", "consent_version": "1.0"},
    )
    assert stale.status_code == 409

    # Extra unknown fields rejected
    extra = client.post(
        API + "/consent",
        headers=student,
        json={"decision": "granted", "consent_version": "2.0", "extra_field": "bad"},
    )
    assert extra.status_code == 422

    # Valid grant appends immutable row
    ok = client.post(
        API + "/consent",
        headers=student,
        json={"decision": "granted", "consent_version": "2.0"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["consent_status"] == "granted"
    assert body["consented_for_current_version"] is True
    assert len(body["history"]) == 1
    assert "ip" not in body["history"][0]

    # Out-of-scope warden and students cannot access staff consent endpoints
    assert client.get(f"{API}/students/{sid}/consent", headers=world["wb"]).status_code == 403
    assert client.get(f"{API}/students/{sid}/consent", headers=student).status_code == 403
    assert (
        client.post(f"{API}/students/{sid}/withdraw", headers=world["wb"], json={"reason": "test"}).status_code
        == 403
    )

    # In-scope warden can view and record withdrawal
    assert client.get(f"{API}/students/{sid}/consent", headers=world["wa"]).status_code == 200
    res = client.post(
        f"{API}/students/{sid}/withdraw",
        headers=world["wa"],
        json={"reason": "Student requested manual fallback"},
    )
    assert res.status_code == 200
    assert res.json()["consent_status"] == "withdrawn"
    assert len(res.json()["history"]) == 2

    # Note/reason must be redacted in audit log
    audit_rows = client.get("/api/v1/audit-log?action=biometrics.", headers=admin).json()
    assert len(audit_rows) >= 2
    withdraw_event = next(r for r in audit_rows if r["action"] == "biometrics.consent_withdrawn")
    assert withdraw_event["after"]["note"] == "[redacted]"

    # Runtime role has append-only privileges on face_consents (no UPDATE/DELETE/TRUNCATE)
    with SessionLocal() as db:
        for priv in ("UPDATE", "DELETE", "TRUNCATE"):
            assert not db.scalar(text(f"SELECT has_table_privilege('face_consents', '{priv}')"))
