from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .conftest import Phone, student_login

API = "/api/v1"
LEAVE = API + "/leaves/requests"


def login(client):
    token = student_login(client, "21CS001", Phone("review")).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def application():
    dep = datetime.now(timezone.utc) + timedelta(hours=1)
    return dict(
        kind="home_leave",
        departure_at=dep.isoformat(),
        expected_return_at=(dep + timedelta(days=1)).isoformat(),
        destination="Home",
        reason="Family",
    )


def approve(client, world, rid):
    path = LEAVE + "/" + rid
    r = client.post(
        path + "/parent-verify", headers=world["wa"], json=dict(verified=True, expected_revision=1)
    )
    assert r.status_code == 200, r.text
    r = client.post(path + "/decision", headers=world["wa"], json=dict(approve=True, expected_revision=2))
    assert r.status_code == 200, r.text


def test_guardian_and_hostel_id_are_managed(client, world, admin):
    h = login(client)
    for field in ("parent_name", "parent_phone", "hostel_member_id", "email"):
        assert (
            client.patch(API + "/students/me/profile", headers=h, json={field: "arbitrary"}).status_code
            == 422
        )
    assert (
        client.patch(API + "/students/me/profile", headers=h, json={"academic_year": "2026"}).status_code
        == 200
    )
    path = API + "/students/" + world["student"]["id"]
    saved = client.patch(path, headers=admin, json=dict(hostel_member_id="ggu-014"))
    assert saved.json()["hostel_member_id"] == "GGU-014"
    assert client.get(API + "/students?q=ggu-014", headers=world["wa"]).json()["total"] == 1
    body = application()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: client.post(LEAVE, headers=h, json=body), range(2)))
    assert sorted(r.status_code for r in results) == [201, 409]
    rid = next(r.json()["id"] for r in results if r.status_code == 201)
    approve(client, world, rid)
    assert client.patch(path, headers=admin, json=dict(parent_phone="9000001111")).status_code == 200
    assert client.get(LEAVE + "/" + rid + "/qr", headers=h).status_code == 409
    assert client.get(LEAVE + "/mine", headers=h).json()[0]["status"] == "cancelled"


def test_repeated_outings_cancel_only_one_and_protect_departures(client, admin, world, monkeypatch):
    from app.routers import gate

    h = login(client)
    dep = datetime.now(timezone.utc) + timedelta(hours=2)
    ret = dep + timedelta(hours=4)
    path = API + "/leaves/outings"
    r = client.post(
        path,
        headers=admin,
        json=dict(
            category="boys",
            outing_date=str(dep.astimezone(timezone(timedelta(hours=5, minutes=30))).date()),
            starts_at=dep.isoformat(),
            ends_at=ret.isoformat(),
            repeat_weekly=True,
        ),
    )
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    assert len(client.get(path, headers=world["wa"]).json()) == 4
    assert client.get(path, headers=world["wb"]).json() == []
    data = dict(
        application(),
        kind="outing",
        outing_window_id=wid,
        departure_at=dep.isoformat(),
        expected_return_at=ret.isoformat(),
    )
    req = client.post(LEAVE, headers=h, json=data)
    assert req.status_code == 201, req.text
    rid = req.json()["id"]
    approve(client, world, rid)
    monkeypatch.setattr(gate, "now", lambda: ret)
    checkout = API + f"/gate/passes/{rid}/checkout"
    assert (
        client.post(checkout, headers=admin, json=dict(expected_revision=3, checked_id=True)).status_code
        == 409
    )
    assert (
        client.patch(
            path + "/" + wid, headers=admin, json=dict(expected_revision=1, status="cancelled")
        ).status_code
        == 200
    )
    monkeypatch.setattr(gate, "now", lambda: dep)
    assert (
        client.post(checkout, headers=admin, json=dict(expected_revision=3, checked_id=True)).status_code
        == 409
    )
    assert len(client.get(path + "?status=scheduled", headers=admin).json()) == 3


def test_room_round_protects_approved_leave(client, admin, world):
    from .test_attendance import open_for_student

    call = open_for_student(client, admin, world, second=True)
    path = f"{API}/attendance/{call}/"
    body = application()
    body["departure_at"] = (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat()
    rid = client.post(LEAVE, headers=login(client), json=body).json()["id"]
    approve(client, world, rid)
    headers = world["wa"]
    room = client.get(path + "rooms", headers=headers).json()["rooms"][0]
    assert sum(b["approved_leave"] for b in room["beds"]) == 1
    targets = [dict(student_id=b["student_id"], revision=0) for b in room["beds"]]
    decision = dict(room_id=room["id"], status="present", checked_in_person=True, targets=targets)
    assert client.post(path + "manual", headers=headers, json=decision).status_code == 409
    for target in targets:
        decision.update(targets=[target], status="leave")
        response = client.post(path + "manual", headers=headers, json=decision)
        assert response.status_code == (200 if target["student_id"] == world["student"]["id"] else 409)


def test_missing_guardian_cannot_be_verified(client, admin, world):
    path = API + "/students/" + world["student"]["id"]
    assert client.patch(path, headers=admin, json={"parent_phone": None}).status_code == 200
    rid = client.post(LEAVE, headers=login(client), json=application()).json()["id"]
    response = client.post(
        LEAVE + "/" + rid + "/parent-verify",
        headers=world["wa"],
        json={"verified": True, "expected_revision": 1},
    )
    assert response.status_code == 409 and response.json()["detail"]["code"] == "GUARDIAN_REQUIRED"


def test_manual_id_check_and_return(client, admin, world, monkeypatch):
    from app.routers import gate

    h = login(client)
    body = application()
    rid = client.post(LEAVE, headers=h, json=body).json()["id"]
    approve(client, world, rid)
    monkeypatch.setattr(gate, "now", lambda: datetime.fromisoformat(body["departure_at"]))
    path = API + f"/gate/passes/{rid}/"
    assert (
        client.post(
            path + "checkout", headers=admin, json=dict(expected_revision=3, checked_id=True)
        ).status_code
        == 200
    )
    assert (
        client.post(
            path + "checkin", headers=admin, json=dict(expected_revision=4, checked_id=True)
        ).status_code
        == 200
    )
