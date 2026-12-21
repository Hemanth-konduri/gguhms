import base64
import hashlib
import os

import numpy as np
import pytest
from sqlalchemy import text

from app import face
from app.config import settings
from app.db import SessionLocal

from .conftest import Phone, student_login

API = "/api/v1/biometrics"


def login(client, phone):
    return {"Authorization": "Bearer " + student_login(client, "21CS001", phone).json()["access_token"]}


def test_manual_and_appeal(client, world, admin):
    student = login(client, Phone("manual-1"))
    path = API + "/reviews"
    assert client.get(path, headers=student).status_code == 403
    for kind in ["manual", "appeal"]:
        row = client.post(path, headers=student, json={"kind": kind})
        assert row.status_code == 200, row.text
        assert client.post(path, headers=student, json={"kind": kind}).status_code == 409
        assert not client.get(path, headers=world["wb"]).json()["items"]
        assert len(client.get(path, headers=world["wa"]).json()["items"]) == 1
        decide = path + "/" + row.json()["id"]
        body = {"status": "confirmed", "outcome": "Verified in person"}
        assert client.post(decide, headers=world["wb"], json=body).status_code == 403
        assert client.post(decide, headers=world["wa"], json=body).status_code == (
            403 if kind == "appeal" else 200
        )
        if kind == "appeal":
            assert client.post(decide, headers=admin, json=body).status_code == 200
        assert client.post(decide, headers=admin, json=body).status_code == 409
        assert (
            client.get(API + "/consent", headers=student).json()["reviews"][0]["outcome"] == body["outcome"]
        )


@pytest.mark.parametrize("end", ["withdraw", "exit", "decline"])
def test_pilot(client, world, monkeypatch, end):
    phone = Phone("linked-1")
    student = login(client, phone)
    monkeypatch.setattr(settings, "biometrics_enabled", True)
    monkeypatch.setattr(settings, "face_template_key", base64.b64encode(os.urandom(32)).decode())

    def send(path, **data):
        return client.post(API + path, headers=student, json=data)

    def start(purpose):
        response = send("/challenge", purpose=purpose)
        assert response.status_code == 200, response.text
        nonce = response.json()["nonce"]
        frames = ["one", "two", "three"]
        digest = hashlib.sha256(".".join(frames).encode()).hexdigest()
        sig = phone.key.sign(f"face-v1:{purpose}:{nonce}:{digest}".encode())
        return dict(nonce=nonce, signature=base64.b64encode(sig).decode(), frames=frames)

    assert send("/challenge", purpose="enroll").status_code == 403
    consent = {"consent_version": settings.biometric_consent_version}
    assert send("/consent", decision="granted", **consent).status_code == 200
    bad = start("enroll")
    assert send("/capture", **bad).status_code == 422
    assert send("/capture", **bad).status_code == 409
    vector = np.eye(128, dtype="<f4")[0]
    monkeypatch.setattr(face, "extract", lambda f, p: vector)
    data = start("enroll")
    assert send("/capture", **(data | {"signature": "bad"})).status_code == 403
    assert send("/capture", **data).status_code == 200
    assert send("/capture", **data).status_code == 409
    assert send("/challenge", purpose="verify").status_code == 409
    with SessionLocal() as db:
        blob = db.scalar(text("select ciphertext from face_templates"))
        assert vector.tobytes() not in blob
    rid = client.get(API + "/consent", headers=student).json()["reviews"][0]["id"]
    result = client.post(
        API + "/reviews/" + rid,
        headers=world["wa"],
        json={"status": "declined" if end == "decline" else "confirmed", "outcome": "Reviewed in person"},
    )
    assert result.status_code == 200, result.text
    if end != "decline":
        assert send("/capture", **start("verify")).json() == {
            "status": "verified",
            "attendance_marked": False,
        }
        vector = np.eye(128, dtype="<f4")[1]
        assert send("/capture", **start("verify")).status_code == 422
        start("verify")
        if end == "withdraw":
            monkeypatch.setattr(settings, "biometrics_enabled", False)
            assert send("/consent", decision="withdrawn", **consent).status_code == 200
        else:
            assert (
                client.post(
                    "/api/v1/students/" + world["student"]["id"] + "/exit", headers=world["wa"]
                ).status_code
                == 200
            )
    with SessionLocal() as db:
        assert not db.scalar(text("select count(*) from face_templates"))
        assert not db.scalar(text("select count(*) from face_challenges"))


def test_encryption_binding_and_integrity(monkeypatch):
    from cryptography.exceptions import InvalidTag

    monkeypatch.setattr(settings, "face_template_key", base64.b64encode(os.urandom(32)).decode())
    monkeypatch.setattr(face, "extract", lambda f, p: np.eye(128, dtype="<f4")[0])
    args = (["a", "b", "c"], ["center", "left", "right"])
    blob = face.evaluate(*args, "student", 7, "request", None)
    for sid, consent, rid, value in [
        ("other", 7, "request", blob),
        ("student", 8, "request", blob),
        ("student", 7, "other", blob),
        ("student", 7, "request", blob[:-1] + bytes([blob[-1] ^ 1])),
    ]:
        with pytest.raises(InvalidTag):
            face.evaluate(*args, sid, consent, rid, value)
    with pytest.raises(ValueError):
        face.evaluate(["a", "a", "a"], args[1], "student", 7, "request", None)


def test_production_pilot_block(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(RuntimeError, match="production"):
        face.validate_setup()


def test_capture_limits(client, world):
    student = login(client, Phone("size-limit"))
    assert client.post(API + "/capture", headers=student, json={"frames": ["a" * 70000]}).status_code == 413
    assert client.post(API + "/reviews", headers=student, json={"kind": "enrollment"}).status_code == 422
    assert client.post(API + "/challenge", headers=student, json={"purpose": "enroll"}).status_code == 403
