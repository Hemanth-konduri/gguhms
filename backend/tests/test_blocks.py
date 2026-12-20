from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from app.db import SessionLocal

from .conftest import Phone, staff_login, student_login

ROOT = "/api/v1/hostels"
BLOCK = {"name": "Krishna Block", "code": " k "}


def paths(world):
    return [ROOT + "/" + world[key]["id"] + "/blocks" for key in ("a", "b")]


def test_categories(client, admin, world):
    url = ROOT + "/" + world["a"]["id"]
    assert world["a"]["category"] == "boys" and world["b"]["category"] == "girls"
    for body in [
        {},
        {"category": "other"},
        {"category": "boys", "name": " "},
        {"category": "boys", "code": " "},
    ]:
        assert client.post(ROOT, headers=admin, json={"code": "x", "name": "Test", **body}).status_code == 422
    for patch in [{"category": None}, {"active": None}, {"name": " "}, {"code": "X"}, {}]:
        assert client.patch(url, headers=admin, json=patch).status_code == 422
    assert client.patch(url, headers=admin, json={"category": "girls"}).status_code == 409
    assert client.patch(url, headers=world["wa"], json={"category": "girls"}).status_code == 403
    assert (
        client.patch(ROOT + "/" + world["b"]["id"], headers=admin, json={"category": "boys"}).json()[
            "category"
        ]
        == "boys"
    )


def test_block_scope(client, admin, world):
    a, b = paths(world)
    assert client.get(a).status_code == 401
    assert client.get(a, headers=world["wb"]).status_code == 403
    assert client.post(a, headers=world["wa"], json=BLOCK).status_code == 403
    assert client.post(a, headers=admin, json=BLOCK).status_code == 201
    assert client.post(b, headers=admin, json=BLOCK).status_code == 201
    item = client.get(a, headers=world["wa"]).json()[0]
    assert item["code"] == "K" and item["rooms"] == 0
    edit = {"revision": 1, "name": "Lake Block"}
    assert client.patch(b + "/" + item["id"], headers=admin, json=edit).status_code == 404
    chief = {
        "role": "chief_warden",
        "categories":["boys","girls"],
        "email": "chief@test.edu",
        "name": "Chief",
        "password": "chief-password-1",
        "hostel_ids": [],
    }
    assert client.post("/api/v1/staff", headers=admin, json=chief).status_code == 201
    who = staff_login(client, chief["email"], chief["password"])
    assert client.get(a, headers=who).json() == [item]
    for actor in [who, world["wa"]]:
        assert client.patch(a + "/" + item["id"], headers=actor, json=edit).status_code == 403
    token = student_login(client, "21CS001", Phone("phone-a")).json()["access_token"]
    assert client.get(a, headers={"Authorization": "Bearer " + token}).status_code == 403
    with SessionLocal() as db:
        assert not db.scalar(text("SELECT has_table_privilege('blocks', 'DELETE')"))
        assert not db.scalar(text("SELECT has_column_privilege('blocks','hostel_id','UPDATE')"))
        assert not db.scalar(text("SELECT has_column_privilege('blocks','code','UPDATE')"))


def test_block_lifecycle(client, admin, world):
    url, _ = paths(world)

    def create(data):
        return client.post(url, headers=admin, json=data)

    for body in [{"name": " "}, {"code": " "}, {"code": "A\nB"}, {"hostel_id": world["b"]["id"]}]:
        assert create({**BLOCK, **body}).status_code == 422
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(create, [BLOCK, BLOCK]))
    assert sorted(x.status_code for x in results) == [201, 409]
    item = next(r.json() for r in results if r.status_code == 201)
    assert create({"code": "Z", "name": " krishna block "}).status_code == 409
    assert create({"code": "K", "name": "New"}).status_code == 409

    def change(**kw):
        return client.patch(url + "/" + item["id"], headers=admin, json={"revision": 1, **kw})

    assert change(code="Y").status_code == 422
    assert change(name="Ganga Block").json()["revision"] == 2
    assert change(active=False).status_code == 409
    assert change(revision=2, active=False).status_code == 200
    rooms = "/api/v1/rooms/" + world["a"]["id"]

    def room(code):
        return client.post(
            rooms, headers=admin, json={"block": code, "floor": 0, "number": "1", "capacity": 3}
        )

    assert room("K").status_code == 409 and room("B").status_code == 409
    assert change(revision=3, active=True).status_code == 200
    assert (
        client.post(
            rooms + "/floors", headers=admin, json={"block": "K", "level": 0, "name": "Ground"}
        ).status_code
        == 201
    )
    assert room("K").status_code == 201
    assert change(revision=4, active=False).status_code == 409
    assert client.get(url, headers=admin).json()[0]["rooms"] == 1
    events = client.get("/api/v1/audit-log", headers=admin).json()
    assert {"block.created", "block.updated"} <= {x["action"] for x in events}


def test_residents_and_inactive_parent(client, admin, world):
    a, b = paths(world)
    item = client.post(a, headers=admin, json={"code": "A", "name": "A Block"}).json()
    assert (
        client.patch(a + "/" + item["id"], headers=admin, json={"revision": 1, "active": False}).status_code
        == 409
    )
    sid = world["student"]["id"]
    assert client.patch("/api/v1/students/" + sid, headers=admin, json={"block": "B"}).status_code == 409
    assert (
        client.patch(ROOT + "/" + world["b"]["id"], headers=admin, json={"active": False}).status_code == 200
    )
    assert client.post(b, headers=admin, json=BLOCK).status_code == 409
