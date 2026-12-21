import io
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from app.db import SessionLocal

from .conftest import staff_login
from .test_phase1 import _xlsx
from .test_security import pending

API = "/api/v1"
STAFF = API + "/staff"
HOSTELS = API + "/hostels"
STUDENTS = API + "/students"
ROOMS = API + "/rooms"
PHONES = API + "/device-change-requests"
PWD = "sample-secret-451"


def create(client, admin, role, tag, **grants):
    body = dict(name=tag, email=tag + "@test.edu", role=role, password=PWD, **grants)
    return client.post(STAFF, headers=admin, json=body)


def login(client, admin, tag, role="warden", **grants):
    response = create(client, admin, role, tag, **grants)
    assert response.status_code == 201, response.text
    return staff_login(client, tag + "@test.edu", PWD)


@pytest.fixture
def blocks(client, admin, world):
    url = HOSTELS + "/" + world["a"]["id"] + "/blocks"
    return {
        code: client.post(url, headers=admin, json={"name": "Block " + code, "code": code}).json()["id"]
        for code in ["A", "B"]
    }


def test_chief_categories(client, admin, world):
    with SessionLocal.begin() as db:
        db.execute(
            text(
                "INSERT INTO hostels(id,code,name,active,created_at) VALUES(gen_random_uuid(),'OLD','Unclassified',true,now())"
            )
        )
    boys = login(client, admin, "boys", "chief_warden", categories=["boys"])
    girls = login(client, admin, "girls", "chief_warden", categories=["girls"])
    both = login(client, admin, "both", "chief_warden", categories=["girls", "boys"])
    a, b = world["a"]["id"], world["b"]["id"]
    for headers, expected in [(boys, [a]), (girls, [b]), (both, [a, b])]:
        assert client.get(STAFF + "/block-options", headers=headers).status_code == 403
        assert [h["id"] for h in client.get(HOSTELS, headers=headers).json()] == expected
        assert [h["id"] for h in client.get(ROOMS, headers=headers).json()] == expected
        assert client.get(STUDENTS, headers=headers).json()["total"] == int(a in expected)
        assert (
            client.patch(
                STUDENTS + "/" + world["student"]["id"], headers=headers, json={"name": "Test"}
            ).status_code
            == 403
        )
    for path in [
        "/hostels/" + a + "/blocks",
        "/students/" + world["student"]["id"],
        "/survey/report?hostel_id=" + a,
        "/location/rules/" + a,
        "/rooms/export.xlsx?hostel_id=" + a,
    ]:
        assert client.get(API + path, headers=girls).status_code == 403
    assert client.patch(HOSTELS + "/" + b, headers=admin, json={"category": "boys"}).status_code == 200
    assert client.get(HOSTELS, headers=girls).json() == []
    assert len(client.get(HOSTELS, headers=boys).json()) == 2


def test_grant_validation_and_conflicts(client, admin, world, blocks):
    a = world["a"]["id"]
    for i, (role, grants) in enumerate(
        [
            ("chief_warden", {}),
            ("chief_warden", dict(categories=["boys", "boys"])),
            ("chief_warden", dict(categories=["boys"], block_ids=[blocks["A"]])),
            ("warden", dict(categories=["girls"])),
            ("super_admin", dict(block_ids=[blocks["B"]])),
            ("warden", dict(block_ids=[str(uuid.uuid4())])),
            ("warden", dict(hostel_ids=[a], block_ids=[blocks["A"]])),
        ]
    ):
        assert create(client, admin, role, "bad" + str(i), **grants).status_code == 400
    user = create(client, admin, "warden", "limited", block_ids=[blocks["A"]]).json()
    headers = staff_login(client, user["email"], PWD)
    path = STAFF + "/" + user["id"]

    def change(bid):
        return client.patch(
            path, headers=admin, json={"block_ids": [bid], "access_revision": user["access_revision"]}
        )

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(change, blocks.values()))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert client.get(STUDENTS, headers=headers).status_code == 401
    event = client.get(API + "/audit-log?action=staff.updated", headers=admin).json()[0]
    assert event["before"]["block_ids"] == [blocks["A"]] and event["after"]["access_revision"] == 2
    assert (
        client.patch(
            path, headers=admin, json={"role": "chief_warden", "categories": ["girls"], "access_revision": 2}
        ).json()["block_ids"]
        == []
    )
    assert (
        client.get(HOSTELS, headers=staff_login(client, user["email"], PWD)).json()[0]["id"]
        == world["b"]["id"]
    )
    with SessionLocal() as db:
        for table in ["warden_blocks", "chief_categories"]:
            assert not db.scalar(text("select has_table_privilege(:t,'UPDATE')"), {"t": table})


def test_block_scoped_operations(client, admin, world, blocks):
    a = world["a"]["id"]
    tag = login(client, admin, "tag", block_ids=[blocks["B"]])
    assert client.get(STAFF + "/block-options", headers=tag).status_code == 403
    assert {b["id"] for b in client.get(STAFF + "/block-options", headers=admin).json()} == set(
        blocks.values()
    )
    profile = client.get(API + "/auth/me", headers=tag).json()
    assert profile["hostel_ids"] == [] and profile["block_ids"] == [blocks["B"]]
    sid = world["student"]["id"]
    rid = pending(client, world)
    assert client.get(PHONES, headers=tag).json() == []
    assert (
        client.post(PHONES + "/" + rid + "/decision", headers=tag, json={"approve": True}).status_code == 403
    )
    person = STUDENTS + "/" + sid
    for method, url, body in [
        ("get", person, None),
        ("get", person + "/history", None),
        ("patch", person, {"name": "Other"}),
        ("post", person + "/exit", {}),
        ("post", person + "/device/revoke", {}),
    ]:
        assert client.request(method, url, headers=tag, json=body).status_code == 403
    for path in [
        "/location/rules/" + a,
        "/survey/report?hostel_id=" + a,
        "/survey/export.xlsx?hostel_id=" + a,
    ]:
        assert client.get(API + path, headers=tag).status_code == 403
    body = {"hostel_id": a, "name": "New", "roll_number": "XX001", "email": "new@test.edu"}
    assert client.post(STUDENTS, headers=tag, json=body).status_code == 403
    data = _xlsx(
        [
            ["X11", "Other", "other@test.edu", None, None, "BH1", "A", "101", None, None],
            ["X12", "Resident", "resident@test.edu", None, None, "BH1", "B", "101", None, None],
        ]
    )
    result = client.post(STUDENTS + "/import", headers=tag, files={"file": ("roster.xlsx", data)}).json()
    assert result["created"] == 1 and len(result["errors"]) == 1
    visible = client.get(STUDENTS, headers=tag).json()
    assert visible["total"] == 1 and visible["items"][0]["roll_number"] == "X12"
    student = visible["items"][0]["id"]
    assert client.patch(STUDENTS + "/" + student, headers=tag, json={"block": "A"}).status_code == 403
    hostel = client.get(HOSTELS, headers=tag).json()[0]
    assert (hostel["students"], hostel["linked"], hostel["whole_hostel"]) == (1, 0, False)
    assert [b["code"] for b in client.get(HOSTELS + "/" + a + "/blocks", headers=tag).json()] == ["B"]
    for code in blocks:
        path = ROOMS + "/" + a
        assert (
            client.post(
                path + "/floors", headers=admin, json={"block": code, "name": "Ground", "level": 0}
            ).status_code
            == 201
        )
        assert (
            client.post(
                path, headers=admin, json={"block": code, "floor": 0, "capacity": 2, "number": "101"}
            ).status_code
            == 201
        )
    move = {"number": "101", "bed": 1, "expected": None}
    for uid, dest, status in [(sid, "B", 403), (student, "A", 403), (student, "B", 200)]:
        assert (
            client.post(path + "/assign/" + uid, headers=tag, json={**move, "block": dest}).status_code
            == status
        )
    h = client.get(ROOMS, headers=tag).json()[0]
    assert (h["capacity"], h["occupied"], h["residents"]) == (2, 1, 1)
    assert len(h["blocks"]) == len(h["floors"]) == len(h["rooms"]) == 1
    wb = load_workbook(io.BytesIO(client.get(ROOMS + "/export.xlsx", headers=tag).content))
    for sheet in ["Blocks", "Floors", "Rooms"]:
        assert wb[sheet].max_row == 2 and wb[sheet]["B2"].value == "B"


def test_mixed_assignments(client, admin, world, blocks):
    a, b = world["a"]["id"], world["b"]["id"]
    headers = login(client, admin, "mixed", hostel_ids=[b], block_ids=[blocks["A"]])
    assert client.get(STUDENTS, headers=headers).json()["total"] == 1
    assert client.get(API + "/location/rules/" + b, headers=headers).status_code == 200
    assert client.get(API + "/location/rules/" + a, headers=headers).status_code == 403
    empty = login(client, admin, "empty")
    assert client.get(HOSTELS, headers=empty).json() == []
    assert client.get(STUDENTS, headers=empty).json()["total"] == 0
    wa = next(x for x in client.get(STAFF, headers=admin).json() if x["email"] == "wa@test.edu")
    assert (
        client.patch(
            STAFF + "/" + wa["id"], headers=admin, json={"hostel_ids": [], "access_revision": 1}
        ).status_code
        == 200
    )
    assert client.get(API + "/administration/overview", headers=admin).json()["unassigned"] == ["BH1 / B"]
    assert (
        client.patch(
            HOSTELS + "/" + a + "/blocks/" + blocks["B"], headers=admin, json={"revision": 1, "active": False}
        ).status_code
        == 200
    )
    assert client.get(API + "/administration/overview", headers=admin).json()["unassigned"] == []


def test_inactive_hostel_scope_and_dashboard(client, admin, world, blocks):
    from .test_location import policy
    from .test_rooms import MOVE, add

    hid = world["a"]["id"]
    sid = world["student"]["id"]
    chief = login(client, admin, "boys-dashboard", "chief_warden", categories=["boys"])
    partial = login(client, admin, "block-dashboard", block_ids=[blocks["A"]])
    dashboard = HOSTELS + "/dashboard"
    overview = API + "/administration/overview"
    for code in ("A", "B"):
        assert (
            client.post(
                f"{ROOMS}/{hid}/floors", headers=admin, json={"block": code, "name": "Ground", "level": 0}
            ).status_code
            == 201
        )
        assert add(client, admin, hid, block=code).status_code == 201
    assert client.post(f"{ROOMS}/{hid}/assign/{sid}", headers=admin, json=MOVE).status_code == 200
    path = f"{API}/location/rules/{hid}?block_id=" + blocks["A"]
    assert client.post(path, headers=admin, json=policy()).status_code == 201
    assert client.get(overview, headers=admin).json()["location_ready_blocks"] == 1
    for headers, expected in [(chief, 2), (world["wa"], 2), (partial, 1)]:
        summary = client.get(dashboard, headers=headers).json()
        assert summary["blocks_count"] == summary["rooms_count"] == expected
        assert summary["capacity_total"] == expected * 2
        assert summary["occupied_beds"] == 1
        assert set(summary["by_category"]) == {"boys"}
    assert client.patch(HOSTELS + "/" + hid, headers=admin, json={"active": False}).status_code == 200
    for headers in [chief, world["wa"], partial]:
        assert client.get(HOSTELS, headers=headers).json() == []
        assert client.get(STUDENTS, headers=headers).json()["total"] == 0
        assert client.get(path, headers=headers).status_code == 403
        assert client.get(dashboard, headers=headers).json()["by_category"] == {}
    assert client.get(API + "/auth/me", headers=partial).json()["block_ids"] == []
    assert create(client, admin, "warden", "inactive", block_ids=[blocks["A"]]).status_code == 400
    assert create(client, admin, "warden", "inactive-parent", hostel_ids=[hid]).status_code == 400
    totals = client.get(overview, headers=admin).json()
    for field in (
        "rooms_total",
        "occupied_beds",
        "blocks_active",
        "floors_active",
        "capacity_total",
        "location_ready_blocks",
        "location_total_blocks",
    ):
        assert totals[field] == 0
    assert client.get(dashboard, headers=admin).json()["capacity_total"] == 0
