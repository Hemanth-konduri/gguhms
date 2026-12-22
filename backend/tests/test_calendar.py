from concurrent.futures import ThreadPoolExecutor

from cryptography.fernet import Fernet
from sqlalchemy import select

from app import push
from app.db import SessionLocal
from app.models import PushJob, PushTarget, now
from app.routers.roll_calls import IST

from .conftest import Phone, student_login
from .test_attendance import open_for_student

URL = "/api/v1/student-calendar"


def test_revoked_during_correction(client, admin, world, monkeypatch):
    from app.models import RefreshToken
    from app.routers import student_calendar

    call = open_for_student(client, admin, world)
    student, _ = login(client)
    finish(client, admin, call)
    original = student_calendar.lock_user

    def revoke(db, uid):
        with SessionLocal.begin() as other:
            other.get(RefreshToken, db.info["auth_session"]).revoked_at = now()
        return original(db, uid)

    monkeypatch.setattr(student_calendar, "lock_user", revoke)
    response = client.post(
        URL + "/requests/" + call, headers=student, json=dict(revision=1, reason="Check register")
    )
    assert response.status_code == 401
    assert client.get(URL + "/requests", headers=admin).json() == []


def login(client, roll="21CS001"):
    pair = student_login(client, roll, Phone(roll)).json()
    return {"Authorization": "Bearer " + pair["access_token"]}, pair["refresh_token"]


def finish(client, admin, call):
    base = f"/api/v1/attendance/{call}/"
    room = client.get(base + "rooms", headers=admin).json()["rooms"][0]
    for bed in room["beds"]:
        body = dict(
            targets=[dict(student_id=bed["student_id"], revision=0)],
            room_id=room["id"],
            checked_in_person=True,
            status="absent" if bed["bed"] == 1 else "present",
        )
        assert client.post(base + "manual", headers=admin, json=body).status_code == 200
    assert client.post(base + "finalize", headers=admin).status_code == 200


def test_calendar(client, admin, world):
    call = open_for_student(client, admin, world, second=True)
    student, _ = login(client)
    other, _ = login(client, "21CS002")
    today = now().astimezone(IST)

    def calendar(h):
        return client.get(URL, headers=h, params=dict(year=today.year, month=today.month))

    assert calendar(admin).status_code == 403
    assert calendar(student).json()["totals"]["entries"] == 0
    assert calendar(student).json()["items"][0]["status"] == "pending"
    finish(client, admin, call)
    assert calendar(student).json()["totals"]["rate"] == 0
    assert calendar(other).json()["totals"]["rate"] == 100
    assert "21CS002" not in calendar(student).text
    body = dict(revision=1, reason="Please check the register")
    url = URL + "/requests/" + call
    assert (
        client.post(url, headers=student, json={**body, "student_id": world["student"]["id"]}).status_code
        == 422
    )
    assert client.post(url, headers=student, json=body).status_code == 201
    assert client.post(url, headers=student, json=body).status_code == 409
    assert client.get(URL + "/requests", headers=world["wa"]).status_code == 403
    assert client.get(URL + "/requests", headers=other).status_code == 403
    assert calendar(other).json()["items"][0]["review"] is None
    item = client.get(URL + "/requests", headers=admin).json()[0]

    def review(h):
        return client.post(
            URL + "/review/" + item["id"], headers=h, json=dict(decision="present", reason="Private register")
        )

    assert review(world["wa"]).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        assert sorted(r.status_code for r in pool.map(review, [admin, admin])) == [200, 409]
    assert calendar(student).json()["totals"]["rate"] == 100
    assert calendar(student).json()["items"][0]["review"] == "approved"
    assert "Private register" not in calendar(student).text
    assert "Private register" not in client.get(f"/api/v1/attendance/{call}/roster", headers=world["wa"]).text
    assert client.post(url, headers=student, json={"revision": 2, "reason": "Follow up"}).status_code == 201
    second = client.get(URL + "/requests", headers=admin).json()[0]
    assert (
        client.post(
            URL + "/review/" + second["id"], headers=admin, json={"decision": "reject", "reason": "Confirmed"}
        ).status_code
        == 200
    )
    assert calendar(student).json()["items"][0]["review"] == "rejected"
    assert calendar(student).json()["totals"]["rate"] == 100


def test_push(client, admin, world, monkeypatch):
    monkeypatch.setattr(push, "credentials", object())
    monkeypatch.setattr(push.settings, "push_key", Fernet.generate_key().decode())
    sent = []
    monkeypatch.setattr(push, "send", lambda token, lang: sent.append((token, lang)))
    call = open_for_student(client, admin, world)
    student, refresh = login(client)
    url = URL + "/preferences"
    body = dict(language="te", token="testphone-token-before-rotation", reminders=True, results=True)
    assert client.post(url, headers=admin, json=body).status_code == 403
    assert client.post(url, headers=student, json=body).status_code == 200
    with SessionLocal() as db:
        push.queue(db, call, "open")
        db.commit()
    body["token"] = "testphone-token-after-rotation"
    assert client.post(url, headers=student, json=body).status_code == 200
    with SessionLocal() as db:
        assert body["token"] not in db.scalar(select(PushTarget)).ciphertext
    assert push.process() and sent == [(body["token"], "te")]
    finish(client, admin, call)
    with SessionLocal() as db:
        assert db.scalar(select(PushJob)).event == "final"
    assert (
        client.post("/api/v1/auth/logout", headers=student, json={"refresh_token": refresh}).status_code
        == 200
    )
    assert not push.process() and len(sent) == 1
    with SessionLocal() as db:
        assert not db.scalar(select(PushTarget))


def test_direct_correction(client, admin, world):
    call = open_for_student(client, admin, world)
    student, _ = login(client)
    finish(client, admin, call)
    assert (
        client.post(
            URL + "/requests/" + call, headers=student, json=dict(revision=1, reason="Check")
        ).status_code
        == 201
    )
    path = f"/api/v1/attendance/{call}/roster/" + world["student"]["id"]
    assert (
        client.post(path, headers=admin, json=dict(revision=1, status="leave", reason="Approved")).status_code
        == 200
    )
    assert client.get(URL + "/requests", headers=admin).json() == []


def test_disabled_and_revoked(client, admin, world, monkeypatch):
    call = open_for_student(client, admin, world)
    student, _ = login(client)
    url = URL + "/preferences"
    body = dict(language="hi", token="test-push-token-for-revocation", reminders=False, results=True)
    assert client.post(url, headers=student, json=body).status_code == 409
    monkeypatch.setattr(push, "credentials", object())
    monkeypatch.setattr(push.settings, "push_key", Fernet.generate_key().decode())
    assert client.post(url, headers=student, json=body).status_code == 200
    with SessionLocal() as db:
        push.queue(db, call, "open")
        db.commit()
    assert not push.process()
    finish(client, admin, call)
    assert (
        client.post(
            url, headers=student, json=dict(language="te", reminders=False, results=False)
        ).status_code
        == 200
    )
    assert not push.process()
    assert not client.get(url, headers=student).json()["results"]


def test_generic_payload(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import patch

    monkeypatch.setattr(
        push, "credentials", SimpleNamespace(valid=True, project_id="test-ggu", token="sample")
    )
    with patch("app.push.requests.post") as send:
        send.return_value.status_code = 200
        assert push.send("token", "te") == "done"
        payload = send.call_args.kwargs["json"]["message"]
        assert payload["notification"] == {"title": "GGU Hostels", "body": push.GENERIC["te"]}
        assert "data" not in payload
        send.return_value.status_code = 429
        assert push.send("token", "en") == "retry"
        send.return_value.status_code = 404
        send.return_value.json.return_value = {"error": {"details": [{"errorCode": "UNREGISTERED"}]}}
        assert push.send("token", "hi") == "remove"
