import base64
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.routers import attendance, roll_calls

from .conftest import Phone, student_login
from .test_location import AP, policy
from .test_rooms import MOVE, add


class KeystoreFormatPhone:
    """Exercise Android's public-key and signature wire formats on the API."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())

    def sign(self, message):
        return base64.b64encode(self.key.sign(message.encode(), ec.ECDSA(hashes.SHA256()))).decode()

    def proof(self, identifier, otp):
        public = self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        return {
            "platform": "android",
            "model": "Pilot",
            "device_uid": "android-pilot",
            "key_alg": "p256",
            "public_key": base64.b64encode(public).decode(),
            "signature": self.sign(f"{identifier}:{otp}"),
        }


def test_transfer_after_signed_fix(client, admin, world):
    call = open_for_student(client, admin, world)
    path = f"/api/v1/attendance/{call}/"
    phone = KeystoreFormatPhone()
    login = student_login(client, "21CS001", phone)
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    nonce = client.post(path + "challenge", headers=headers).json()["nonce"]
    stamp = int(time.time() * 1000)
    data = dict(
        nonce=nonce,
        lat_e7=170005000,
        lng_e7=810005000,
        accuracy_mm=4000,
        timestamp_ms=stamp,
        mock=False,
        bssid=AP,
    )
    payload = f"{nonce}|170005000|810005000|4000|{stamp}|0|{AP}"
    data["signature"] = phone.sign("location-v1|" + payload)
    assert client.post(path + "verify", headers=headers, json=data).status_code == 403
    data["signature"] = phone.sign(f"attendance-v1|{call}|" + payload)
    assert client.post(path + "verify", headers=headers, json=data).json()["result"] == "awaiting_identity"
    sid = world["student"]["id"]
    student = "/api/v1/students/" + sid
    original = client.get(student, headers=admin).json()["assignment_id"]
    transfer = {"hostel_id": world["b"]["id"], "block": "B", "room": "201", "expected_assignment": original}
    moved = client.post(student + "/transfer", headers=admin, json=transfer)
    assert moved.status_code == 200, moved.text
    assert client.get(path + "pending", headers=world["wa"]).json() == []
    assert (
        client.post(
            path + "confirm", headers=world["wa"], json={"nonce": nonce, "checked_in_person": True}
        ).status_code
        == 409
    )
    assert client.get("/api/v1/attendance/current", headers=headers).status_code == 401
    assert client.post(f"/api/v1/roll-calls/{call}/close", headers=admin).status_code == 200
    item = client.get(path + "roster", headers=world["wa"]).json()["items"][0]
    assert item["student_id"] is None and item["roll_number"] is None and item["status"] == "pending"
    assert (
        client.post(
            path + "roster/" + sid,
            headers=world["wa"],
            json={"status": "absent", "revision": 0, "reason": "old roster"},
        ).status_code
        == 403
    )


def open_for_student(client, admin, world, second=False):
    hid = world["a"]["id"]
    bid = client.post(
        f"/api/v1/hostels/{hid}/blocks", headers=admin, json={"code": "A", "name": "River"}
    ).json()["id"]
    assert (
        client.post(f"/api/v1/location/rules/{hid}?block_id={bid}", headers=admin, json=policy()).status_code
        == 201
    )
    rooms = f"/api/v1/rooms/{hid}"
    assert (
        client.post(
            rooms + "/floors", headers=admin, json={"block": "A", "level": 0, "name": "Ground"}
        ).status_code
        == 201
    )
    assert add(client, admin, hid).status_code == 201
    assert (
        client.post(rooms + "/assign/" + world["student"]["id"], headers=admin, json=MOVE).status_code == 200
    )
    if second:
        other = client.post(
            "/api/v1/students",
            headers=admin,
            json=dict(
                name="Second Student",
                roll_number="21CS002",
                email="second@test.edu",
                hostel_id=hid,
                block="A",
                room="101",
                bed=2,
                date_of_birth="2004-01-01",
            ),
        ).json()
        assert other["bed"] == 2
    stamp = roll_calls.now().astimezone(roll_calls.IST)
    call = client.post(
        "/api/v1/roll-calls",
        headers=admin,
        json={
            "block_id": bid,
            "day": stamp.date().isoformat(),
            "start": stamp.strftime("%H:%M"),
            "minutes": 30,
        },
    ).json()["id"]
    assert client.post(f"/api/v1/roll-calls/{call}/open", headers=admin).status_code == 200
    return call


def test_signed_evidence(client, admin, world, monkeypatch):
    call = open_for_student(client, admin, world)
    path = f"/api/v1/attendance/{call}/"
    phone = Phone("attendance-test")
    auth = {"Authorization": "Bearer " + student_login(client, "21CS001", phone).json()["access_token"]}
    current = "/api/v1/attendance/current"
    assert client.get(current, headers=auth).json()["call_id"] == call

    def signed(**changes):
        nonce = client.post(path + "challenge", headers=auth).json()["nonce"]
        fix = dict(
            nonce=nonce,
            lat_e7=170005000,
            lng_e7=810005000,
            accuracy_mm=4000,
            timestamp_ms=int(time.time() * 1000),
            mock=False,
            bssid=AP,
        )
        fix.update(changes)
        msg = f"attendance-v1|{call}|" + "|".join(
            str(int(v)) if isinstance(v, bool) else str(v) for v in fix.values()
        )
        fix["signature"] = base64.b64encode(phone.key.sign(msg.encode())).decode()
        return fix

    def submit(fix):
        return client.post(path + "verify", headers=auth, json=fix)

    expired = signed()
    with monkeypatch.context() as patch:
        patch.setattr(attendance, "now", lambda: roll_calls.now() + timedelta(seconds=91))
        assert submit(expired).status_code == 409
    mock = signed(mock=True)
    assert submit(mock).json()["reason"] == "MOCK_LOCATION"
    assert submit(mock).status_code == 409
    fix = signed()
    assert submit({**fix, "accuracy_mm": 1}).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(submit, [fix, fix]))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert next(r for r in results if r.status_code == 200).json()["result"] == "awaiting_identity"
    assert client.get(current, headers=auth).json()["status"] == "awaiting_identity"
    assert client.get(path + "pending", headers=auth).status_code == 403
    assert client.get(path + "pending", headers=world["wa"]).json()[0]["nonce"] == fix["nonce"]

    view = client.get(path + "rooms", headers=admin).json()["rooms"][0]
    assert view["beds"][0]["nonce"] == fix["nonce"]
    manual = dict(
        checked_in_person=True,
        room_id=view["id"],
        status="present",
        targets=[dict(student_id=world["student"]["id"], revision=0)],
    )
    assert client.post(path + "manual", headers=admin, json=manual).status_code == 409

    # Replacing the location policy invalidates outstanding checks on both screens.
    hid = world["a"]["id"]
    bid = client.get(f"/api/v1/hostels/{hid}/blocks", headers=admin).json()[0]["id"]
    assert (
        client.post(
            f"/api/v1/location/rules/{hid}?block_id={bid}",
            headers=admin,
            json={**policy(), "expected_version": 1},
        ).status_code
        == 201
    )
    assert client.get(current, headers=auth).json()["status"] == "ready"
    assert client.get(path + "pending", headers=admin).json() == []
    assert client.get(path + "rooms", headers=admin).json()["rooms"][0]["beds"][0]["nonce"] is None
    fix = signed()
    assert submit(fix).json()["result"] == "awaiting_identity"

    def confirm(h):
        return client.post(
            path + "confirm", headers=h, json={"nonce": fix["nonce"], "checked_in_person": True}
        )

    assert confirm(world["wb"]).status_code == 404
    with monkeypatch.context() as patch:
        patch.setattr(attendance, "now", lambda: roll_calls.now() + timedelta(minutes=6))
        assert confirm(admin).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(confirm, [admin, world["wa"]]))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert client.post(path + "challenge", headers=auth).status_code == 409
    assert client.get(path + "pending", headers=admin).json() == []
    assert client.get(current, headers=auth).json()["status"] == "verified"
    assert client.get("/api/v1/attendance/latest", headers=auth).json()["status"] == "present"
    roster = path + "roster"
    assert client.get(roster, headers=auth).status_code == 403
    assert client.get(roster, headers=world["wb"]).status_code == 404
    row = client.get(roster, headers=world["wa"]).json()["items"][0]
    assert row["status"] == "present" and row["revision"] == 1
    url = roster + "/" + row["student_id"]
    decision = {"reason": "Checked register", "revision": 1, "status": "late"}
    assert client.post(url, headers=admin, json=decision).status_code == 409
    assert client.post(f"/api/v1/roll-calls/{call}/close", headers=admin).status_code == 200
    assert client.get(current, headers=auth).json()["status"] == "unavailable"
    assert client.post(path + "challenge", headers=auth).status_code == 409
    assert client.post(url, headers=world["wb"], json=decision).status_code == 404
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda h: client.post(url, headers=h, json=decision), [admin, world["wa"]]))
    assert sorted(r.status_code for r in results) == [200, 409]
    receipt = client.get("/api/v1/attendance/latest", headers=auth).json()
    assert receipt["status"] == "late" and "reason" not in receipt
    log = client.get("/api/v1/audit-log?action=attendance.reconciled", headers=admin).json()
    assert len(log) == 1 and log[0]["before"]["status"] == "present"
    assert log[0]["after"]["reason"] == "Checked register"


def test_pending_reconciliation(client, admin, world):
    from .test_staff_scope import login

    call = open_for_student(client, admin, world)
    chief = login(client, admin, "chief-record", "chief_warden", categories=["boys"])
    client.post(f"/api/v1/roll-calls/{call}/close", headers=admin)
    path = f"/api/v1/attendance/{call}/roster"
    roster = client.get(path, headers=chief).json()
    assert roster["closed"] and roster["items"][0]["status"] == "pending"
    url = path + "/" + world["student"]["id"]
    body = {"revision": 0, "status": "absent", "reason": "Manual register"}
    assert client.post(url, headers=chief, json=body).status_code == 403
    assert client.post(url, headers=admin, json={**body, "reason": " "}).status_code == 422
    assert client.post(url, headers=world["wa"], json=body).status_code == 200
    body.update(status="leave", revision=1, reason="Approved leave")
    assert client.post(url, headers=admin, json=body).json() == {"status": "leave", "revision": 2}


def test_room_round(client, admin, world):
    from .test_staff_scope import login

    chief = login(client, admin, "chief-round", "chief_warden", categories=["boys"])
    call = open_for_student(client, admin, world)
    base = "/api/v1/attendance/"
    path = base + call + "/"
    w = world["wa"]
    assert client.get(base + "rounds", headers=w).json()[0]["id"] == call
    assert client.get(path + "rooms", headers=world["wb"]).status_code == 404
    room = client.get(path + "rooms", headers=chief).json()["rooms"][0]
    assert room["capacity"] == 2 and room["beds"][0]["status"] == "pending"
    assert client.post(path + "finalize", headers=w).status_code == 409
    target = dict(student_id=world["student"]["id"], revision=0)
    body = dict(room_id=room["id"], targets=[target], checked_in_person=True, status="absent")

    def save(h):
        return client.post(path + "manual", headers=h, json=body)

    assert save(chief).status_code == 403
    assert save(world["wb"]).status_code == 404
    with ThreadPoolExecutor(2) as pool:
        assert sorted(r.status_code for r in pool.map(save, [w, admin])) == [200, 409]
    assert client.get(path + "rooms", headers=w).json()["totals"]["absent"] == 1
    target["revision"] = 1
    body["status"] = "present"
    assert save(w).status_code == 422
    body["reason"] = "Returned to room"
    assert save(w).status_code == 200
    assert client.post(path + "finalize", headers=w).status_code == 200
    assert save(w).status_code == 409
    assert client.get(path + "roster", headers=w).json()["finalized"]
    decision = dict(revision=2, status="late", reason="Reviewed arrival")
    url = path + "roster/" + target["student_id"]
    assert client.post(url, headers=w, json=decision).status_code == 403
    assert client.post(url, headers=admin, json=decision).status_code == 200


def test_room_bulk(client, admin, world):
    call = open_for_student(client, admin, world, second=True)
    path = f"/api/v1/attendance/{call}/"
    w = world["wa"]
    room = client.get(path + "rooms", headers=w).json()["rooms"][0]
    targets = [dict(student_id=b["student_id"], revision=0) for b in room["beds"]]
    assert len(targets) == 2
    body = dict(targets=targets, room_id=room["id"], status="present", checked_in_person=True)

    def save(**changes):
        return client.post(path + "manual", headers=w, json={**body, **changes})

    assert save(status="absent").status_code == 422
    assert save(checked_in_person=False).status_code == 422
    assert save(targets=targets * 2).status_code == 422
    assert save().json() == {"saved": 2}
    assert save().status_code == 409
    view = client.get(path + "rooms", headers=w).json()
    assert view["totals"]["present"] == 2 and view["totals"]["pending"] == 0
    assert all(b["source"] == "Staff" for b in view["rooms"][0]["beds"])
    phone = Phone("manual-check")
    auth = {"Authorization": "Bearer " + student_login(client, "21CS001", phone).json()["access_token"]}
    assert client.post(path + "challenge", headers=auth).status_code == 409
    assert client.get("/api/v1/attendance/current", headers=auth).json()["attendance"] == "present"
