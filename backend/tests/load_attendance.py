"""Opt-in benchmark. conftest confines destructive fixtures to local hostel_test."""

import base64
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select

from app.db import SessionLocal
from app.models import (
    Allocation,
    AttendanceRecord,
    Device,
    RefreshToken,
    RollMember,
    Room,
    Student,
    User,
    now,
)
from app.security import make_access_token

from .conftest import Phone
from .test_attendance import open_for_student
from .test_location import AP


def seed(hid, call):
    rows = {model: [] for model in (User, Student, Room, Allocation, RollMember, Device, RefreshToken)}
    phones, rooms = [], []
    for i in range(2000):
        sid, assignment = uuid4(), uuid4()
        bed = i % 4 + 1
        if bed == 1:
            room, number = uuid4(), str(1000 + i // 4)
            rows[Room].append(dict(id=room, hostel_id=hid, block="A", floor=0, number=number, capacity=4))
            rooms.append(dict(room_id=str(room), targets=[], status="present", checked_in_person=True))
        rooms[-1]["targets"].append(dict(student_id=str(sid), revision=0))
        rows[User].append(dict(id=sid, name="Pilot", role="student"))
        rows[Student].append(dict(user_id=sid, hostel_id=hid, block="A", room=number, roll_number=f"TEST{i}"))
        rows[Allocation].append(
            dict(student_id=sid, hostel_id=hid, room_id=room, capacity=4, bed=bed, assignment_id=assignment)
        )
        rows[RollMember].append(
            dict(call_id=call, student_id=sid, room=number, bed=bed, assignment_id=assignment)
        )
        if i < 128:
            did, session = uuid4(), uuid4()
            phone = Phone(str(did))
            proof = phone.proof("test", "test")
            del proof["signature"]
            rows[Device].append(dict(id=did, student_id=sid, **proof))
            rows[RefreshToken].append(
                dict(
                    id=session,
                    user_id=sid,
                    device_id=did,
                    token_hash=secrets.token_hex(32),
                    expires_at=now() + timedelta(minutes=30),
                )
            )
            phones.append(
                (phone, {"Authorization": "Bearer " + make_access_token(sid, "student", did, session)})
            )
    with SessionLocal.begin() as db:
        for model, data in rows.items():
            db.execute(insert(model), data)
    return phones, rooms[32:]


def test_campus_burst(client, admin, world):
    call = open_for_student(client, admin, world)
    phones, rooms = seed(UUID(world["a"]["id"]), UUID(call))
    path = f"/api/v1/attendance/{call}/"
    staff = world["wa"]

    def student(entry):
        start = time.perf_counter()
        phone, headers = entry
        challenge = client.post(path + "challenge", headers=headers)
        assert challenge.status_code == 200, challenge.text
        nonce = challenge.json()["nonce"]
        stamp = int(time.time() * 1000)
        msg = f"attendance-v1|{call}|{nonce}|170005000|810005000|4000|{stamp}|0|{AP}"
        fix = dict(
            nonce=nonce,
            lat_e7=170005000,
            lng_e7=810005000,
            accuracy_mm=4000,
            timestamp_ms=stamp,
            mock=False,
            bssid=AP,
            signature=base64.b64encode(phone.key.sign(msg.encode())).decode(),
        )
        response = client.post(path + "verify", headers=headers, json=fix)
        assert response.json().get("result") == "awaiting_identity", response.text
        confirmed = client.post(
            path + "confirm", headers=staff, json=dict(nonce=nonce, checked_in_person=True)
        )
        assert confirmed.status_code == 200, confirmed.text
        return time.perf_counter() - start

    def room(body):
        start = time.perf_counter()
        r = client.post(path + "manual", headers=staff, json=body)
        assert r.status_code in (200, 409), r.text
        if r.status_code == 200:
            assert r.json()["saved"] == 4
        return r.status_code, time.perf_counter() - start

    def report(label, times):
        times.sort()
        print(
            label,
            len(times),
            "p50/p95/max ms",
            *(round(times[i] * 1000) for i in (len(times) // 2, int(0.95 * len(times)), -1)),
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        report("signed + staff confirmation", list(pool.map(student, phones)))
        results = list(pool.map(room, [rooms[0]] * 8 + rooms[1:]))
        assert sum(code == 409 for code, _ in results) == 7
        report("room save", [t for code, t in results if code == 200])
    with SessionLocal() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(AttendanceRecord)
                .where(
                    AttendanceRecord.call_id == UUID(call),
                    AttendanceRecord.status == "present",
                    AttendanceRecord.revision == 1,
                )
            )
            == 2000
        )
    view = client.get(path + "rooms", headers=staff)
    assert view.status_code == 200
    assert view.json()["totals"]["pending"] == 1
