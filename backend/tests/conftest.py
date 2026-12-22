"""Tests run against a real PostgreSQL database named in TEST_DATABASE_URL."""

import base64
import os
import secrets

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url

url = make_url(os.environ["TEST_DATABASE_URL"])
if url.database != "hostel_test" or url.host not in ("127.0.0.1", "localhost") or url.query:
    raise RuntimeError("Use a dedicated local hostel_test database only")
os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
os.environ["APP_ENV"] = "test"
os.environ["CORS_ORIGINS"] = "http://localhost:5173"
os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)
os.environ["OTP_SECRET"] = secrets.token_urlsafe(48)
os.environ["DEV_MODE"] = "true"

import pytest  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

ADMIN_EMAIL, ADMIN_PASSWORD = "admin@test.edu", "admin-password-1"


cleanup_engine = create_engine(url, hide_parameters=True)


@event.listens_for(engine, "begin")
def limited_role(connection):
    connection.exec_driver_sql("SET LOCAL ROLE hostel_runtime")


@pytest.fixture(autouse=True)
def clean_db():
    with cleanup_engine.begin() as connection:
        if connection.scalar(text("SELECT current_database()")) != "hostel_test":
            raise RuntimeError("Refusing non-test database")
        connection.execute(text("TRUNCATE " + ", ".join(t.name for t in Base.metadata.sorted_tables)))
    with SessionLocal() as db:
        db.add(
            User(
                role="super_admin",
                name="Admin",
                email=ADMIN_EMAIL,
                password_hash=hash_password(ADMIN_PASSWORD),
            )
        )
        db.commit()
    yield


@pytest.fixture
def client():
    return TestClient(app)


class Phone:
    """A simulated student phone holding its own Ed25519 key."""

    def __init__(self, uid: str):
        self.uid = uid
        self.key = Ed25519PrivateKey.generate()

    def proof(self, identifier: str, otp: str) -> dict:
        public = self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        return {
            "device_uid": self.uid,
            "platform": "android",
            "model": "Test Phone",
            "key_alg": "ed25519",
            "public_key": base64.b64encode(public).decode(),
            "signature": base64.b64encode(self.key.sign(f"{identifier}:{otp}".encode())).decode(),
        }


def staff_login(client, email, password) -> dict:
    r = client.post("/api/v1/auth/otp/request", json={"identifier": email, "password": password})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/auth/otp/verify", json={"identifier": email, "otp": r.json()["dev_otp"]})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def student_login(client, roll, phone: Phone):
    otp = client.post("/api/v1/auth/otp/request", json={"identifier": roll}).json()["dev_otp"]
    return client.post(
        "/api/v1/auth/otp/verify", json={"identifier": roll, "otp": otp, "device": phone.proof(roll, otp)}
    )


@pytest.fixture
def admin(client):
    return staff_login(client, ADMIN_EMAIL, ADMIN_PASSWORD)


@pytest.fixture
def world(client, admin):
    """Two hostels, one warden per hostel, one student in hostel A."""
    api = "/api/v1"
    a = client.post(
        f"{api}/hostels", json={"code": "BH1", "name": "Boys Hostel 1", "category": "boys"}, headers=admin
    ).json()
    b = client.post(
        f"{api}/hostels", json={"code": "GH1", "name": "Girls Hostel 1", "category": "girls"}, headers=admin
    ).json()
    for email, hostel in (("wa@test.edu", a), ("wb@test.edu", b)):
        r = client.post(
            f"{api}/staff",
            headers=admin,
            json={
                "name": "Warden " + hostel["code"],
                "email": email,
                "role": "warden",
                "password": "warden-password-1",
                "hostel_ids": [hostel["id"]],
            },
        )
        assert r.status_code == 201, r.text
    wa = staff_login(client, "wa@test.edu", "warden-password-1")
    wb = staff_login(client, "wb@test.edu", "warden-password-1")
    r = client.post(
        f"{api}/students",
        headers=wa,
        json={
            "name": "Asha Rao",
            "roll_number": "21cs001",
            "email": "21cs001@test.edu",
            "hostel_id": a["id"],
            "block": "A",
            "room": "101",
            "date_of_birth": "2004-06-15",
            "parent_phone": "9000000001",
        },
    )
    assert r.status_code == 201, r.text
    return {"a": a, "b": b, "wa": wa, "wb": wb, "student": r.json()}
