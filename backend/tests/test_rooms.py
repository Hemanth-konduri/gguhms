import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from openpyxl import load_workbook

from .conftest import Phone, staff_login, student_login
from .test_phase1 import _xlsx

API = "/api/v1"
ROOMS = API + "/rooms"
STUDENTS = API + "/students"
ROOM = {"block": "a", "floor": 0, "number": "101", "capacity": 2}
MOVE = {"block": "A", "number": "101", "bed": 1, "expected": None}


@pytest.fixture(autouse=True)
def registered_blocks(client, admin, world):
    for hostel, code in [("a", "A"), ("b", "A"), ("b", "=1+1")]:
        url = API + "/hostels/" + world[hostel]["id"] + "/blocks"
        assert client.post(url, headers=admin, json={"name": code, "code": code}).status_code == 201
        path = ROOMS + "/" + world[hostel]["id"] + "/floors"
        assert (
            client.post(path, headers=admin, json={"block": code, "level": 0, "name": "Ground"}).status_code
            == 201
        )


def add(client, headers, hid, **kw):
    return client.post(ROOMS + "/" + hid, headers=headers, json={**ROOM, **kw})


def admit(client, headers, hid, n, **kw):
    return client.post(
        STUDENTS,
        headers=headers,
        json={
            "name": "Student " + str(n),
            "email": f"s{n}@test.edu",
            "roll_number": f"AA{n}",
            "hostel_id": hid,
            "block": "a",
            "room": "101",
            **kw,
        },
    )


def test_room_access_and_report(client, admin, world):
    a, b = world["a"]["id"], world["b"]["id"]
    sid = world["student"]["id"]
    assert add(client, admin, a).status_code == 201
    assert add(client, admin, b, block="=1+1").status_code == 201
    assert add(client, world["wa"], a).status_code == 403
    assert client.get(ROOMS + "?hostel_id=" + b, headers=world["wa"]).status_code == 403
    assert client.get(ROOMS + "/export.xlsx?hostel_id=" + a, headers=world["wb"]).status_code == 403
    assert client.post(f"{ROOMS}/{a}/assign/{sid}", headers=world["wb"], json=MOVE).status_code == 403
    assert client.post(f"{ROOMS}/{b}/assign/{sid}", headers=world["wb"], json=MOVE).status_code == 404
    assert len(client.get(ROOMS, headers=world["wa"]).json()) == 1
    chief = {
        "role": "chief_warden",
        "categories": ["boys", "girls"],
        "email": "chief@test.edu",
        "name": "Chief",
        "password": "chief-password-1",
        "hostel_ids": [],
    }
    assert client.post(API + "/staff", headers=admin, json=chief).status_code == 201
    who = staff_login(client, chief["email"], chief["password"])
    assert len(client.get(ROOMS, headers=who).json()) == 2
    assert add(client, who, a).status_code == 403
    assert client.post(f"{ROOMS}/{a}/assign/{sid}", headers=who, json=MOVE).status_code == 403
    login = student_login(client, "21CS001", Phone("phone-a")).json()
    assert client.get(ROOMS, headers={"Authorization": "Bearer " + login["access_token"]}).status_code == 403
    wb = load_workbook(io.BytesIO(client.get(ROOMS + "/export.xlsx", headers=admin).content))
    assert wb["Rooms"]["B3"].data_type == "s" and wb["Rooms"]["B3"].value == "=1+1"
    assert wb["Hostels"]["H2"].value == 1


def test_reconcile_resize_stale_and_exit(client, admin, world):
    hid = world["a"]["id"]
    sid = world["student"]["id"]
    url = f"{ROOMS}/{hid}/assign/{sid}"
    r = add(client, admin, hid).json()
    path = f"{ROOMS}/{hid}/" + r["id"]
    assert add(client, admin, hid, block=" A ").status_code == 409
    assert add(client, admin, hid, capacity=-1).status_code == 422
    assert add(client, admin, hid, capacity=0).status_code == 400
    assert admit(client, admin, hid, 3).status_code == 409
    assert client.patch(STUDENTS + "/" + sid, headers=admin, json={"room": "102"}).status_code == 409
    assert client.post(url, json=MOVE, headers=world["wa"]).status_code == 200
    assert client.post(url, json=MOVE, headers=admin).status_code == 409
    assert client.get(STUDENTS + "?unassigned=true", headers=admin).json()["total"] == 0
    new = {**ROOM, "revision": 1, "capacity": 3}
    assert client.patch(path, json=new, headers=admin).status_code == 200
    assert client.patch(path, json=new, headers=admin).status_code == 409
    token = client.get(STUDENTS + "/" + sid, headers=admin).json()["assignment_id"]
    assert client.post(url, json={**MOVE, "expected": token, "bed": 3}, headers=admin).status_code == 200
    assert client.patch(path, json={**ROOM, "revision": 2}, headers=admin).status_code == 409
    exit_url = STUDENTS + "/" + sid + "/exit"
    assert client.post(exit_url, json={"hostel_id": hid}, headers=admin).status_code == 422
    assert client.post(exit_url, json={}, headers=admin).status_code == 409
    assert client.post(exit_url, json={"expected_assignment": token}, headers=admin).status_code == 409
    current = client.get(STUDENTS + "/" + sid, headers=admin).json()["assignment_id"]
    assert client.post(exit_url, json={"expected_assignment": current}, headers=admin).status_code == 200
    entries = client.get(STUDENTS + "/" + sid + "/placements", headers=admin).json()["items"]
    assert [(e["kind"], e["bed"]) for e in entries] == [("released", 3), ("moved", 3), ("assigned", 1)]
    assert client.post(url, json=MOVE, headers=admin).status_code == 404
    assert client.patch(path, json={**ROOM, "capacity": 0, "revision": 2}, headers=admin).status_code == 200
    assert admit(client, admin, hid, 5).status_code == 409
    actions = {a["action"] for a in client.get(API + "/audit-log", headers=admin).json()}
    assert {"room.created", "room.updated", "bed.moved", "bed.assigned"} <= actions


def test_concurrent_beds(client, admin, world):
    hid = world["b"]["id"]
    assert add(client, admin, hid).status_code == 201
    with ThreadPoolExecutor(2) as pool:
        result = list(pool.map(lambda i: admit(client, admin, hid, i, bed=2), [1, 2]))
    assert sorted(r.status_code for r in result) == [201, 409]
    assert admit(client, admin, hid, 3, room="999").status_code == 409
    assert admit(client, admin, hid, 4).json()["bed"] == 1
    assert admit(client, admin, hid, 5).status_code == 409
    report = client.get(ROOMS, headers=world["wb"]).json()[0]
    assert report["occupied"] == report["capacity"] == report["residents"] == 2


def test_atomic_transfer(client, admin, world):
    a, b = world["a"]["id"], world["b"]["id"]
    sid = world["student"]["id"]
    for hid in (a, b):
        assert add(client, admin, hid).status_code == 201
    assert client.post(f"{ROOMS}/{a}/assign/{sid}", headers=admin, json=MOVE).status_code == 200
    assert admit(client, admin, b, 6).status_code == 201
    url = STUDENTS + "/" + sid + "/transfer"
    current = client.get(STUDENTS + "/" + sid, headers=admin).json()["assignment_id"]
    data = {"hostel_id": b, "block": "A", "room": "101", "bed": 1, "expected_assignment": current}
    assert client.post(url, headers=admin, json=data).status_code == 409
    assert client.get(STUDENTS + "/" + sid, headers=world["wa"]).json()["bed"] == 1
    assert (
        client.post(url, headers=admin, json={**data, "bed": 2, "expected_assignment": None}).status_code
        == 409
    )
    history = STUDENTS + "/" + sid + "/placements"
    assert client.get(history, headers=admin).json()["total"] == 1
    assert client.post(url, headers=admin, json={**data, "bed": 2}).json()["bed"] == 2
    events = client.get(history, headers=admin).json()["items"]
    assert [(e["kind"], e["bed"]) for e in events] == [("assigned", 2), ("released", 1), ("assigned", 1)]
    assert events[0]["hostel"] != events[1]["hostel"]
    assert client.get(ROOMS, headers=world["wa"]).json()[0]["occupied"] == 0
    assert client.get(STUDENTS + "/" + sid, headers=world["wa"]).status_code == 403


def test_import_and_inactive(client, admin, world):
    hid = world["b"]["id"]
    assert add(client, admin, hid, capacity=1).status_code == 201
    contents = _xlsx(
        [
            [f"AA{i}", "Student", f"student{i}@test.edu", None, None, "GH1", "A", 101, None, None]
            for i in (1, 2)
        ]
    )
    response = client.post(
        STUDENTS + "/import", headers=world["wb"], files={"file": ("students.xlsx", contents)}
    )
    assert response.json()["created"] == 1 and response.json()["errors"][0]["row"] == 3
    assert client.patch(API + "/hostels/" + hid, headers=admin, json={"active": False}).status_code == 200
    assert add(client, admin, hid, number="103").status_code == 409
    assert admit(client, admin, hid, 3).status_code == 409


def test_room_filters_and_direct_constraints(client, world, admin):
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.db import SessionLocal

    h = world["b"]["id"]
    room = add(client, admin, h).json()
    first = admit(client, admin, h, 1).json()
    second = admit(client, admin, h, 2).json()
    for headers, n in [(admin, 2), (world["wa"], 0), (world["wb"], 2)]:
        assert client.get(STUDENTS + "?room_id=" + room["id"], headers=headers).json()["total"] == n
    for bed in [first["bed"], 3, 0]:
        with pytest.raises(IntegrityError), SessionLocal.begin() as db:
            db.execute(
                text("UPDATE bed_allocations SET bed=:bed WHERE student_id=:student"),
                {"bed": bed, "student": second["id"]},
            )
    with pytest.raises(IntegrityError), SessionLocal.begin() as db:
        db.execute(text("UPDATE rooms SET capacity=1 WHERE id=:id"), {"id": room["id"]})
    assert client.patch(STUDENTS + "/" + first["id"], headers=admin, json={"bed": 2}).status_code == 422


def test_floor_permissions_and_validation(client, admin, world):
    hid = world["b"]["id"]
    url = f"{ROOMS}/{hid}/floors"
    body = {"block": "A", "name": "First floor", "level": 1}
    for user in [world["wa"], world["wb"]]:
        assert client.post(url, headers=user, json=body).status_code == 403
    assert client.post(url, json=body).status_code == 401
    for invalid in [
        {"level": True},
        {"level": -11},
        {"level": 201},
        {"level": "1"},
        {"name": "  "},
        {"active": True},
        {"block": ""},
    ]:
        assert client.post(url, headers=admin, json={**body, **invalid}).status_code == 422
    for duplicate in [{"block": "W"}, {"level": 0}, {"name": " ground "}]:
        assert client.post(url, headers=admin, json={**body, **duplicate}).status_code == 409
    assert add(client, admin, hid, floor=1).status_code == 409

    def create(_):
        return client.post(url, headers=admin, json=body)

    with ThreadPoolExecutor(2) as pool:
        result = list(pool.map(create, range(2)))
    assert sorted(r.status_code for r in result) == [201, 409]
    floor = next(r.json() for r in result if r.status_code == 201)
    patch = {"name": "Upper", "revision": 1}
    path = url + "/" + floor["id"]
    assert client.patch(path, headers=world["wb"], json=patch).status_code == 403
    assert client.patch(path.replace(hid, world["a"]["id"]), headers=admin, json=patch).status_code == 404
    assert client.patch(path, headers=admin, json={**patch, "level": 2}).status_code == 422
    assert client.patch(path, headers=admin, json=patch).json()["revision"] == 2
    assert client.patch(path, headers=admin, json=patch).status_code == 409
    assert add(client, admin, hid, floor=1, block="=1+1").status_code == 409
    assert add(client, admin, hid, floor=1).status_code == 201
    events = client.get(API + "/audit-log?entity=floor", headers=admin).json()
    assert {"floor.created", "floor.updated"} == {e["action"] for e in events}


def test_floor_closure(client, admin, world):
    hid = world["b"]["id"]
    url = f"{ROOMS}/{hid}"
    floor = client.post(
        url + "/floors", headers=admin, json={"block": "A", "level": -1, "name": "Basement"}
    ).json()
    path = url + "/floors/" + floor["id"]
    room = add(client, admin, hid, floor=-1).json()
    change = {"revision": 1, "active": False}
    assert client.patch(path, headers=admin, json=change).status_code == 409
    edit = url + "/" + room["id"]
    assert (
        client.patch(
            edit, headers=admin, json={**ROOM, "floor": -1, "revision": 1, "capacity": 0}
        ).status_code
        == 200
    )
    assert client.patch(path, headers=admin, json=change).status_code == 200
    assert add(client, admin, hid, floor=-1, number="999").status_code == 409
    assert client.patch(edit, headers=admin, json={**ROOM, "floor": -1, "revision": 2}).status_code == 409
    assert client.patch(path, headers=admin, json={"revision": 2, "active": True}).status_code == 200
    assert client.patch(edit, headers=admin, json={**ROOM, "floor": -1, "revision": 2}).status_code == 200
    assert admit(client, admin, hid, 1).status_code == 201
    assert client.patch(edit, headers=admin, json={**ROOM, "floor": 0, "revision": 3}).status_code == 409


def test_occupancy_by_floor_and_block(client, admin, world):
    hid = world["b"]["id"]
    url = f"{ROOMS}/{hid}"
    assert (
        client.post(
            url + "/floors", headers=admin, json={"block": "A", "level": 1, "name": "=1+1"}
        ).status_code
        == 201
    )
    assert add(client, admin, hid).status_code == 201
    assert add(client, admin, hid, number="201", floor=1, capacity=4).status_code == 201
    assert admit(client, admin, hid, 1).status_code == 201
    report = client.get(ROOMS, headers=world["wb"]).json()
    assert len(report) == 1 and report[0]["id"] == hid
    h = report[0]
    a = next(x for x in h["blocks"] if x["code"] == "A")
    assert (a["rooms"], a["capacity"], a["occupied"]) == (2, 6, 1)
    assert [(x["level"], x["capacity"], x["occupied"]) for x in h["floors"] if x["block"] == "A"] == [
        (0, 2, 1),
        (1, 4, 0),
    ]
    for groups in (h["blocks"], h["floors"]):
        for key in ("capacity", "occupied"):
            assert sum(x[key] for x in groups) == h[key]
    wb = load_workbook(io.BytesIO(client.get(ROOMS + "/export.xlsx", headers=world["wb"]).content))
    assert set(wb.sheetnames) == {"Hostels", "Blocks", "Floors", "Rooms"}
    target = next(row for row in wb["Floors"].iter_rows() if row[3].value == "=1+1")
    assert target[3].data_type == "s" and target[0].value == "GH1" and target[8].value == 4


def test_floor_constraints_and_grants(client, admin, world):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.db import SessionLocal

    hid = world["b"]["id"]
    room = add(client, admin, hid).json()
    with SessionLocal() as db:
        assert not db.scalar(text("SELECT has_table_privilege('floors','DELETE')"))
        for col in ["hostel_id", "block", "level", "id"]:
            assert not db.scalar(text("SELECT has_column_privilege('floors',:col,'UPDATE')"), {"col": col})
    with pytest.raises(IntegrityError), SessionLocal.begin() as db:
        db.execute(text("UPDATE rooms SET floor=18 WHERE id=:id"), {"id": room["id"]})


def test_placement_history_access_and_rollback(client, admin, world):
    from .test_staff_scope import login

    hid = world["a"]["id"]
    sid = world["student"]["id"]
    path = STUDENTS + "/" + sid
    url = path + "/placements"
    move = f"{ROOMS}/{hid}/assign/{sid}"
    assert add(client, admin, hid).status_code == 201
    assert client.get(url, headers=admin).json()["total"] == 0
    assert client.post(move, headers=world["wa"], json=MOVE).status_code == 200
    token = student_login(client, "21CS001", Phone("allocation-test")).json()["access_token"]
    student = {"Authorization": "Bearer " + token}
    chief = login(client, admin, "chief", "chief_warden", categories=["boys"])
    for headers in [student, chief, world["wa"], world["wb"]]:
        assert client.get(url, headers=headers).status_code == 403
    assert client.get(url).status_code == 401
    assert client.get(API + "/auth/me", headers=student).json()["student"]["bed"] == 1
    previous = client.get(path, headers=admin).json()
    assert previous["floor"] == 0
    assert (
        client.post(
            move, headers=admin, json=MOVE | {"expected": previous["assignment_id"], "bed": 2}
        ).status_code
        == 200
    )
    profile = client.get(API + "/auth/me", headers=student).json()["student"]
    assert profile["bed"] == 2 and profile["floor"] == 0 and profile["hostel"]
    assert (
        client.post(path + "/transfer", headers=admin, json={"hostel_id": world["b"]["id"]}).status_code
        == 409
    )
    assert client.get(url + "?limit=1", headers=admin).json()["items"][0]["kind"] == "moved"
    events = client.get(url, headers=admin).json()
    assert [(e["kind"], e["bed"]) for e in events["items"]] == [("moved", 2), ("assigned", 1)]
    assert client.get(url + "?limit=1&offset=1", headers=admin).json()["items"] == events["items"][1:]


def test_excel_named_beds(client, admin, world):
    from openpyxl import Workbook

    from app.routers.students import IMPORT_COLUMNS

    hid = world["b"]["id"]
    assert add(client, admin, hid).status_code == 201
    wb = Workbook()
    ws = wb.active
    ws.append([*IMPORT_COLUMNS, "bed"])
    for i, bed in enumerate([2, 2, 1.5, True, 0, 501, None]):
        ws.append([f"EX{i}", "Student", f"ex{i}@test.edu", None, None, "GH1", "A", "101", None, None, bed])

    def submit():
        stream = io.BytesIO()
        wb.save(stream)
        return client.post(
            STUDENTS + "/import", headers=world["wb"], files={"file": ("beds.xlsx", stream.getvalue())}
        )

    result = submit().json()
    assert result["created"] == 2 and [e["row"] for e in result["errors"]] == [3, 4, 5, 6, 7]
    students = client.get(STUDENTS, headers=world["wb"]).json()["items"]
    assert [(s["roll_number"], s["bed"], s["floor"]) for s in students] == [("EX0", 2, 0), ("EX6", 1, 0)]
    ws.cell(row=1, column=12, value="BED")
    assert submit().status_code == 400


def test_database_protects_placements(client, admin, world):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    from app.db import SessionLocal

    hid = world["b"]["id"]
    assert add(client, admin, hid).status_code == 201
    assert admit(client, admin, hid, 9).status_code == 201
    for sql in [
        "UPDATE students SET block=NULL",
        "UPDATE students SET room='999'",
        "UPDATE students SET left_on=current_date",
        "UPDATE rooms SET number='999'",
        "UPDATE bed_allocations SET bed=2",
    ]:
        with pytest.raises(IntegrityError), SessionLocal.begin() as db:
            db.execute(text(sql))
    with SessionLocal() as db:
        assert db.scalar(text("select count(*) from placement_events")) == 1
        assert not db.scalar(
            text("select has_table_privilege('placement_events','INSERT,UPDATE,DELETE,TRUNCATE')")
        )
