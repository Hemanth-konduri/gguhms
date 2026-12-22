from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from sqlalchemy import select, text

from app.db import SessionLocal
from app.models import RollMember, Student
from app.routers import roll_calls

from .conftest import Phone, student_login
from .test_staff_scope import login


def test_lifecycle(client, admin, world, monkeypatch):
    hid = world["a"]["id"]
    block = client.post(
        f"/api/v1/hostels/{hid}/blocks", headers=admin, json={"name": "North", "code": "A"}
    ).json()
    clock = datetime(2029, 1, 1, 20, 0, tzinfo=roll_calls.IST)
    monkeypatch.setattr(roll_calls, "now", lambda: clock)
    path = "/api/v1/roll-calls"
    body = {"day": "2029-01-01", "start": "20:01", "minutes": 20, "block_id": block["id"]}
    for invalid_day in ("0001-01-01", "9999-01-01"):
        assert client.post(path, headers=admin, json={**body, "day": invalid_day}).status_code == 422
    chief = login(client, admin, "chief-roll", "chief_warden", categories=["boys"])
    assert client.post(path, headers=chief, json=body).status_code == 403
    assert client.post(path, headers=world["wb"], json=body).status_code == 404
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda h: client.post(path, headers=h, json=body), [admin, world["wa"]]))
    assert sorted(r.status_code for r in results) == [201, 409]
    url = path + "/" + next(r.json()["id"] for r in results if r.status_code == 201)
    assert client.post(url + "/open", headers=admin).status_code == 409
    assert client.post(url + "/cancel", headers=world["wb"]).status_code == 404
    adjacent = client.post(path, headers=admin, json={**body, "start": "20:21"})
    assert adjacent.status_code == 201
    assert client.post(path + "/" + adjacent.json()["id"] + "/cancel", headers=admin).status_code == 200
    clock += timedelta(minutes=1)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda h: client.post(url + "/open", headers=h), [admin, world["wa"]]))
    assert sorted(r.status_code for r in results) == [200, 409]
    with SessionLocal.begin() as db:
        member = db.scalar(select(RollMember))
        assert str(member.student_id) == world["student"]["id"] and member.assignment_id is None
        assert not db.scalar(text("SELECT has_table_privilege('roll_members','UPDATE,DELETE')"))
        db.get(Student, member.student_id).block = "B"

    def current():
        return client.get(path, headers=chief, params={"block_id": block["id"]}).json()

    cancelled, opened = current()
    assert cancelled["status"] == "cancelled" and opened["residents"] == 1 and opened["status"] == "open"
    assert client.post(url + "/cancel", headers=admin).status_code == 409
    assert client.post(url + "/close", headers=chief).status_code == 403
    assert client.post(url + "/close", headers=world["wa"]).status_code == 200
    assert current()[1]["status"] == "closed"
    res = client.post(path, headers=admin, json={**body, "start": "20:21"})
    url = path + "/" + res.json()["id"]
    clock += timedelta(minutes=20)
    assert client.post(url + "/open", headers=admin).status_code == 409
    clock += timedelta(minutes=20)
    assert client.post(url + "/open", headers=admin).status_code == 409
    assert "expired" in [r["status"] for r in current()]
    with SessionLocal.begin() as db:
        db.get(Student, member.student_id).block = "A"
    fresh = client.post(path, headers=admin, json={**body, "start": "20:41"})
    fresh_url = path + "/" + fresh.json()["id"]
    assert client.post(fresh_url + "/open", headers=world["wa"]).status_code == 200
    clock += timedelta(minutes=20)
    assert current()[0]["status"] == "closed"
    assert client.post(fresh_url + "/close", headers=world["wa"]).status_code == 409


def test_preview_window_access_and_verified_placement(client, world, admin):
    hid = world["a"]["id"]
    block = client.post(
        f"/api/v1/hostels/{hid}/blocks", headers=admin, json={"name": "River Hall", "code": "A"}
    ).json()
    path = "/api/v1/roll-calls/preview"
    params = {"block_id": block["id"], "day": "2028-02-29", "start": "23:45", "minutes": 30}
    assert client.get(path, params=params).status_code == 401
    student = student_login(client, "21CS001", Phone("preview-phone")).json()
    assert (
        client.get(
            path, headers={"Authorization": "Bearer " + student["access_token"]}, params=params
        ).status_code
        == 403
    )
    assert client.get(path, headers=world["wb"], params=params).status_code == 404
    peer = client.post(
        f"/api/v1/hostels/{hid}/blocks", headers=admin, json={"name": "Hill Hall", "code": "B"}
    ).json()
    limited = login(client, admin, "block-only", block_ids=[peer["id"]])
    assert client.get(path, headers=limited, params=params).status_code == 404
    assert (
        client.get(path, headers=limited, params={**params, "block_id": peer["id"]}).json()["residents"] == 0
    )
    chief = login(client, admin, "chief-preview", "chief_warden", categories=["boys"])
    assert client.get(path, headers=chief, params=params).status_code == 200
    r = client.get(path, headers=world["wa"], params=params)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "block": "River Hall",
        "starts_at": "2028-02-29T23:45:00+05:30",
        "ends_at": "2028-03-01T00:15:00+05:30",
        "residents": 1,
        "confirmed_beds": 0,
        "awaiting_placement": 1,
    }
    rooms = f"/api/v1/rooms/{hid}"
    assert (
        client.post(
            rooms + "/floors", headers=admin, json={"block": "A", "level": 0, "name": "Ground"}
        ).status_code
        == 201
    )
    assert (
        client.post(
            rooms, headers=admin, json={"block": "A", "floor": 0, "number": "101", "capacity": 2}
        ).status_code
        == 201
    )
    assert (
        client.post(
            rooms + "/assign/" + world["student"]["id"],
            headers=admin,
            json={"block": "A", "number": "101", "bed": 1, "expected": None},
        ).status_code
        == 200
    )
    preview = client.get(path, headers=admin, params=params).json()
    assert (preview["residents"], preview["confirmed_beds"], preview["awaiting_placement"]) == (1, 1, 0)
    for invalid in ({"start": "24:00"}, {"minutes": 0}, {"day": "2027-02-29"}):
        assert client.get(path, headers=admin, params={**params, **invalid}).status_code == 422
