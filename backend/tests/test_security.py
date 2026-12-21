import io
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import load_workbook
from sqlalchemy import select, update

from app.config import Settings, settings
from app.db import SessionLocal
from app.models import OtpCode, User, now
from app.routers import auth, students

from .conftest import ADMIN_EMAIL, ADMIN_PASSWORD, Phone, student_login
from .test_phase1 import _xlsx
from .test_survey import record, sample

API = "/api/v1"
AUTH = API + "/auth"
DEVICES = API + "/device-change-requests"
LOGIN = {"identifier": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
WEB = {"origin": "http://localhost:5173", "x-hostel-client": "admin"}


def code(client, headers=None):
    return client.post(AUTH + "/otp/request", json=LOGIN, headers=headers).json()["dev_otp"]


def verify(client, otp, headers=None):
    return client.post(AUTH + "/otp/verify", json={"identifier": ADMIN_EMAIL, "otp": otp}, headers=headers)


def bearer(pair):
    return {"Authorization": "Bearer " + pair["access_token"]}


def production():
    config = Settings()
    config.environment = "production"
    config.dev_mode = False
    config.smtp_host = "mail.test.edu"
    config.smtp_from = "admin@test.edu"
    config.cors_origins = ["https://admin.test.edu"]
    config.database_url = "postgresql+psycopg://runtime@db/application"
    config.jwt_secret = secrets.token_urlsafe(48)
    config.otp_secret = secrets.token_urlsafe(48)
    config.validate()
    return config


@pytest.mark.parametrize(
    "field,bad",
    [
        ("dev_mode", True),
        ("smtp_host", ""),
        ("jwt_secret", "x" * 64),
        ("otp_secret", "replace-with-another-48-random-characters"),
        ("cors_origins", ["http://admin.test.edu"]),
        ("cors_origins", ["https://*.test.edu"]),
        ("otp_max_attempts", 50),
    ],
)
def test_config_fails_closed(field, bad):
    config = production()
    setattr(config, field, bad)
    with pytest.raises(RuntimeError):
        config.validate()


def test_equal_secrets():
    config = production()
    config.jwt_secret = config.otp_secret
    with pytest.raises(RuntimeError):
        config.validate()


def test_mail_failure_rollback_no_disclosure(client, monkeypatch, caplog):
    monkeypatch.setattr(settings, "dev_mode", False)
    monkeypatch.setattr(auth, "new_otp", lambda: "812394")
    with patch("app.notify.smtplib.SMTP", side_effect=OSError("812394")):
        r = client.post(AUTH + "/otp/request", json=LOGIN)
    assert r.status_code == 503 and "812394" not in r.text + caplog.text
    assert verify(client, "812394").status_code == 401
    with SessionLocal() as db:
        assert db.scalar(select(OtpCode)) is None


def test_mail_delivery(client, monkeypatch, caplog):
    monkeypatch.setattr(settings, "dev_mode", False)
    monkeypatch.setattr(auth, "new_otp", lambda: "823456")
    with patch("app.notify.smtplib.SMTP") as smtp:
        r = client.post(AUTH + "/otp/request", json=LOGIN)
        channel = smtp.return_value.__enter__.return_value
        channel.starttls.assert_called_once()
        message = channel.send_message.call_args.args[0]
        assert message["To"] == ADMIN_EMAIL and "823456" in message.get_content()
    assert r.json() == {"sent": True} and "823456" not in caplog.text
    assert verify(client, "823456").status_code == 200


def test_resend_invalidates_older_codes(client, monkeypatch):
    codes = iter(["123456", "456789"])
    monkeypatch.setattr(auth, "new_otp", lambda: next(codes))
    old, new = code(client), code(client)
    assert verify(client, new).status_code == 200
    assert verify(client, old).status_code == 401


def test_concurrent_verify_and_refresh(client):
    otp = code(client)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: verify(client, otp), range(2)))
        assert sorted(r.status_code for r in results) == [200, 401]
        tokens = next(r.json() for r in results if r.status_code == 200)
        replies = list(
            pool.map(
                lambda _: client.post(AUTH + "/refresh", json={"refresh_token": tokens["refresh_token"]}),
                range(2),
            )
        )
        assert sorted(r.status_code for r in replies) == [200, 401]


def test_password_limits_and_generic_errors(client):
    for email in (ADMIN_EMAIL, "unknown@test.edu"):
        for _ in range(5):
            result = client.post(AUTH + "/otp/request", json={"identifier": email, "password": "invalid"})
            assert result.status_code == 401 and result.json()["detail"]["code"] == "BAD_CREDENTIALS"
        assert client.post(AUTH + "/otp/request", json={"identifier": email.upper()}).status_code == 429


def test_logout_revokes_access_and_refresh(client):
    pair = verify(client, code(client)).json()
    payload = {"refresh_token": pair["refresh_token"]}
    assert client.post(AUTH + "/logout", json=payload).status_code == 200
    assert client.get(AUTH + "/me", headers=bearer(pair)).status_code == 401
    assert client.post(AUTH + "/refresh", json=payload).status_code == 401


def test_browser_cookie_and_origin(client):
    reply = verify(client, code(client, WEB), WEB)
    assert "refresh_token" not in reply.json()
    assert "HttpOnly" in reply.headers["set-cookie"] and "SameSite=strict" in reply.headers["set-cookie"]
    assert reply.headers["cache-control"] == "no-store"
    for headers in ({"origin": WEB["origin"]}, {**WEB, "origin": "https://unknown.test.edu"}):
        assert client.post(AUTH + "/refresh", json={}, headers=headers).status_code == 403
    assert client.post(AUTH + "/refresh", json={}, headers=WEB).status_code == 200
    assert client.post(AUTH + "/logout", json={}, headers=WEB).status_code == 200
    assert client.post(AUTH + "/refresh", json={}, headers=WEB).status_code == 401
    assert client.get(AUTH + "/me", headers=bearer(reply.json())).status_code == 401


def test_password_change_kills_code_and_session(client, admin):
    pair = verify(client, code(client)).json()
    old = code(client)
    assert (
        client.patch(
            API + "/staff/" + pair["user_id"], json={"password": "changed-test-password"}, headers=admin
        ).status_code
        == 200
    )
    assert verify(client, old).status_code == 401
    assert client.get(AUTH + "/me", headers=admin).status_code == 401
    assert client.post(AUTH + "/refresh", json={"refresh_token": pair["refresh_token"]}).status_code == 401


def test_disable_reenable(client, admin, world):
    user = client.get(AUTH + "/me", headers=world["wa"]).json()["id"]
    for status in ("disabled", "active"):
        assert client.patch(API + "/staff/" + user, headers=admin, json={"status": status}).status_code == 200
        assert client.get(AUTH + "/me", headers=world["wa"]).status_code == 401


def test_dual_email_proof(client, admin, world, monkeypatch):
    sid = world["student"]["id"]
    path = API + "/students/" + sid
    new = {"email": "updated@test.edu"}
    sent = {}
    monkeypatch.setattr(students, "send_code", lambda address, otp, purpose: sent.update({address: otp}))
    student = bearer(student_login(client, "21CS001", Phone("first")).json())
    for actor in (world["wa"], admin):
        assert client.patch(path, headers=actor, json=new).status_code == 403
    monkeypatch.setattr(settings, "dev_mode", False)
    path += "/email-change"
    assert client.post(path, headers=world["wa"], json=new).status_code == 403
    assert client.post(path, headers=admin, json=new).json() == {"sent": True}
    body = {"old_code": sent["21cs001@test.edu"], "new_code": sent[new["email"]]}
    assert client.post(path + "/confirm", headers=admin, json=body).status_code == 403
    assert (
        client.post(
            path + "/confirm", headers=student, json={**body, "old_code": body["new_code"]}
        ).status_code
        == 400
    )
    assert client.post(path + "/confirm", headers=student, json=body).status_code == 200
    assert client.get(AUTH + "/me", headers=student).status_code == 401
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.email == new["email"]))


def pending(client, world):
    assert student_login(client, "21CS001", Phone("original")).status_code == 200
    assert student_login(client, "21CS001", Phone("second")).status_code == 409
    return client.get(DEVICES, headers=world["wa"]).json()[0]["id"]


def test_superseded_and_parallel_approval(client, world):
    old = pending(client, world)
    phone = Phone("third")
    assert student_login(client, "21CS001", phone).status_code == 409
    new = client.get(DEVICES, headers=world["wa"]).json()[0]["id"]

    def approve(rid):
        return client.post(
            f"{DEVICES}/{rid}/decision", headers=world["wa"], json={"approve": True}
        ).status_code

    assert new != old and approve(old) == 409
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(approve, [new, new])) == [200, 409]
    assert student_login(client, "21CS001", phone).status_code == 200


@pytest.mark.parametrize("op", ["exit", "device/revoke", "transfer", "expire"])
def test_cancel_recovery(client, admin, world, op, monkeypatch):
    rid = pending(client, world)
    if op == "expire":
        monkeypatch.setattr("app.routers.devices.now", lambda: now() + timedelta(days=2))
        assert client.get(DEVICES, headers=admin).json() == []
    else:
        r = client.post(
            API + "/students/" + world["student"]["id"] + "/" + op,
            headers=admin,
            json={"hostel_id": world["b"]["id"]} if op == "transfer" else {},
        )
        assert r.status_code == 200
    assert client.post(f"{DEVICES}/{rid}/decision", headers=admin, json={"approve": True}).status_code == 409
    if op == "device/revoke":
        assert student_login(client, "21CS001", Phone("third")).status_code == 409


def test_spreadsheet_limits(client, world):
    archive = io.BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as z:
        z.writestr("large", bytes(26 * 1024 * 1024))
    for data, status in (
        (archive.getvalue(), 400),
        (b"bad", 400),
        (_xlsx([["=1+2"]]), 400),
        (_xlsx([["test"]] * 2001), 400),
        (bytes(10 * 1024 * 1024 + 1), 413),
    ):
        r = client.post(API + "/students/import", headers=world["wa"], files={"file": ("test.xlsx", data)})
        assert r.status_code == status


def test_survey_export_literals_and_mock_exclusion(client, world):
    hid = world["a"]["id"]
    data = sample(hid, "room", 0, 0, wifi="aa:bb:cc:dd:ee:ff")
    data.update(wifi_ssid="=1+2", note="=1+2")
    record(client, world["wa"], data)
    data["readings"][0]["is_mock"] = True
    record(client, world["wa"], data)
    params = {"hostel_id": hid}
    report = client.get(API + "/survey/report", headers=world["wa"], params=params).json()
    assert report["mock_excluded"] == 1 and report["inside"]["samples"] == 1
    result = client.get(API + "/survey/export.xlsx", headers=world["wa"], params=params)
    workbook = load_workbook(io.BytesIO(result.content))
    for cell in (workbook["Wi-Fi access points"]["B2"], workbook["Samples"]["E2"]):
        assert cell.value == "=1+2" and cell.data_type == "s"


def test_validation_no_echo(client):
    secret = "private" * 40
    r = client.post(AUTH + "/otp/request", json={**LOGIN, "password": secret})
    assert r.status_code == 422 and secret not in r.text


def test_production_transport_and_cookie(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "dev_mode", False)

    origin = "https://admin.test.edu"
    monkeypatch.setattr(settings, "cors_origins", [origin])
    headers = {**WEB, "origin": origin}
    monkeypatch.setattr(auth, "new_otp", lambda: "113399")
    with TestClient(app) as plain:
        assert plain.get("/health").status_code == 400
    with TestClient(app, base_url="https://api.test.edu") as secure, patch("app.notify.smtplib.SMTP"):
        r = secure.post(AUTH + "/otp/request", headers=headers, json=LOGIN)
        assert r.json() == {"sent": True}
        response = verify(secure, "113399", headers)
        assert response.status_code == 200
        cookie = response.headers["set-cookie"]
        assert "__Host-hostel=" in cookie and "Secure" in cookie and "HttpOnly" in cookie
        assert "refresh_token" not in response.json()
        assert secure.post(AUTH + "/refresh", headers=headers, json={}).status_code == 200


def test_source_limit(client):
    from app.models import AuthLimit
    from app.security import hash_otp

    with SessionLocal.begin() as db:
        db.add(AuthLimit(key=hash_otp("request", "source:testclient"), count=120, started=now()))
    assert client.post(AUTH + "/otp/request", json=LOGIN).status_code == 429


def test_transfer_scope_and_logs(client, world, admin):
    path = API + "/students/" + world["student"]["id"]
    assert client.patch(path, headers=world["wa"], json={"parent_phone": "555555"}).status_code == 200
    assert "555555" not in client.get(API + "/audit-log", headers=admin).text
    assert "555555" not in client.get(API + "/students", headers=admin).text
    assert (
        client.post(path + "/transfer", headers=admin, json={"hostel_id": world["b"]["id"]}).status_code
        == 200
    )
    assert client.get(path, headers=world["wa"]).status_code == 403
    assert client.get(path, headers=world["wb"]).status_code == 200


def test_purge_expired(monkeypatch, client):
    from app.cli import main

    code(client)
    with SessionLocal.begin() as db:
        db.execute(update(OtpCode).values(expires_at=now() - timedelta(seconds=5)))
    monkeypatch.setattr("sys.argv", ["cli", "purge-expired"])
    main()
    with SessionLocal() as db:
        assert db.scalar(select(OtpCode)) is None


def test_runtime_privileges():
    from sqlalchemy import text

    with SessionLocal() as db:
        assert db.scalar(text("SELECT current_user")) == "hostel_runtime"
        for privilege in ["UPDATE", "DELETE", "TRUNCATE"]:
            assert not db.scalar(text("SELECT has_table_privilege('audit_log',:p)"), {"p": privilege})
        assert not db.scalar(text("SELECT has_schema_privilege('public','CREATE')"))


def test_chief_and_cross_hostel_matrix(client, world, admin):
    from .conftest import staff_login

    chief = {
        "name": "Chief",
        "role": "chief_warden",
        "categories": ["boys", "girls"],
        "email": "chief@test.edu",
        "password": "chief-password-1",
    }
    assert client.post(API + "/staff", headers=admin, json=chief).status_code == 201
    headers = staff_login(client, chief["email"], chief["password"])
    sid = world["student"]["id"]
    path = API + "/students/" + sid
    rid = pending(client, world)
    hid = world["a"]["id"]
    data = sample(hid, "room", 0, 0)
    recorded = record(client, world["wa"], data)
    for actor in [headers, world["wb"]]:
        for method, url, payload in [
            ("patch", path, {"room": "222"}),
            ("post", path + "/device/revoke", {}),
            ("post", path + "/exit", {}),
            ("post", path + "/transfer", {"hostel_id": hid}),
            ("post", path + "/email-change", {"email": "change@test.edu"}),
            ("post", DEVICES + "/" + rid + "/decision", {"approve": True}),
            ("post", API + "/survey/samples", data),
            ("delete", API + "/survey/samples/" + recorded["id"], None),
            ("patch", API + "/hostels/" + hid, {"active": False}),
            ("post", API + "/staff", chief),
        ]:
            assert client.request(method, url, headers=actor, json=payload).status_code == 403
        for url in ["/audit-log", "/staff"]:
            assert client.get(API + url, headers=actor).status_code == 403
    assert (
        client.get(API + "/survey/export.xlsx", headers=world["wb"], params={"hostel_id": hid}).status_code
        == 403
    )
    assert (
        client.get(API + "/survey/export.xlsx", headers=headers, params={"hostel_id": hid}).status_code == 200
    )


def test_logout_with_just_rotated_refresh(client):
    login = verify(client, code(client)).json()
    payload = {"refresh_token": login["refresh_token"]}
    rotated = client.post(AUTH + "/refresh", json=payload).json()
    assert client.post(AUTH + "/logout", headers=bearer(login), json=payload).status_code == 200
    assert client.get(AUTH + "/me", headers=bearer(rotated)).status_code == 401


def test_immutable_request_fields():
    from sqlalchemy import text

    with SessionLocal() as db:
        for column in (
            "student_id",
            "device_uid",
            "public_key",
            "key_alg",
            "platform",
            "model",
            "created_at",
        ):
            assert not db.scalar(
                text("SELECT has_column_privilege('device_change_requests',:c,'UPDATE')"), {"c": column}
            )


def test_email_change_needs_delivery(client, world, admin):
    path = API + "/students/" + world["student"]["id"] + "/email-change"
    assert client.post(path, headers=admin, json={"email": "other@test.edu"}).status_code == 503


def test_disabled_delivery(client, monkeypatch):
    monkeypatch.setattr(settings, "mail_provider", "disabled")
    assert client.get(API + "/sign-in-status").json() == {"available": False}
    assert client.post(AUTH + "/otp/request", json=LOGIN).status_code == 503
    assert verify(client, "123456").status_code == 503


def test_gmail_delivery(client, monkeypatch):
    monkeypatch.setattr(settings, "dev_mode", False)
    monkeypatch.setattr(settings, "mail_provider", "gmail")
    monkeypatch.setattr(settings, "smtp_user", "sender@example.org")
    monkeypatch.setattr(settings, "smtp_password", "test pass")
    with patch("app.notify.smtplib.SMTP") as smtp:
        assert client.post(AUTH + "/otp/request", json=LOGIN).json() == {"sent": True}
        smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=10)
        channel = smtp.return_value.__enter__.return_value
        channel.starttls.assert_called_once()
        channel.login.assert_called_once_with("sender@example.org", "testpass")


@pytest.mark.parametrize("status", [201, 401, 302])
def test_brevo(client, monkeypatch, status, caplog):
    monkeypatch.setattr(settings, "dev_mode", False)
    monkeypatch.setattr(settings, "mail_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_api_key", "test-key")
    monkeypatch.setattr(auth, "new_otp", lambda: "952734")
    with patch("app.notify.http.client.HTTPSConnection") as conn:
        conn.return_value.getresponse.return_value.status = status
        result = client.post(AUTH + "/otp/request", json=LOGIN)
        assert result.status_code == (200 if status == 201 else 503)
        conn.assert_called_once_with("api.brevo.com", timeout=10)
        method, url, data, headers = conn.return_value.request.call_args.args
        assert (method, url) == ("POST", "/v3/smtp/email")
        assert ADMIN_EMAIL in data and "952734" in data and headers["api-key"] == "test-key"
        assert "952734" not in result.text + caplog.text
        assert verify(client, "952734").status_code == (200 if status == 201 else 401)
