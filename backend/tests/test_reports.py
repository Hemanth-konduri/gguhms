from datetime import datetime, timedelta
from io import BytesIO

from openpyxl import load_workbook

from app.routers.reports import summarize
from app.routers.roll_calls import IST

from .conftest import Phone, student_login
from .test_attendance import open_for_student
from .test_staff_scope import login


def test_rate():
    assert summarize(dict(present=1, late=1, absent=1, leave=2, pending=3))["rate"] == 66.7


def test_attendance_reports(client, admin, world):

    call = open_for_student(client, admin, world, second=True)
    w = world["wa"]
    chief = login(client, admin, "chief-report", "chief_warden", categories=["boys"])
    base = "/api/v1/attendance/" + call + "/"
    info = client.get("/api/v1/attendance/rounds", headers=w).json()[0]

    day = (datetime.fromisoformat(info["ends_at"]) - timedelta(minutes=30)).astimezone(IST).date()
    path = "/api/v1/reports/attendance"
    params = {"start": day, "end": day}

    def get(h, **filters):
        return client.get(path, headers=h, params={**params, **filters})

    assert get(w).json()["calls"] == []
    overview = "/api/v1/reports/overview"
    pending = client.get(overview, headers=chief).json()
    assert pending["pending_beds"] == 2 and pending["unfinished"] == 1
    assert pending["totals"]["rate"] is None and pending["corrections"] is None
    assert client.get(overview, headers=world["wb"]).json()["blocks"] == []
    assert client.get(overview + "?days=31", headers=w).status_code == 422
    assert client.get(overview).status_code == 401
    assert get(w, final_only=False).json()["totals"] == dict(
        entries=2, pending=2, absent=0, late=0, present=0, leave=0, rate=None
    )
    assert get(admin, start=day - timedelta(days=93)).status_code == 422
    assert get(admin, end=day - timedelta(days=1)).status_code == 422
    room = client.get(base + "rooms", headers=w).json()["rooms"][0]
    for bed, status in zip(room["beds"], ["present", "absent"], strict=True):
        body = dict(
            room_id=room["id"],
            targets=[dict(student_id=bed["student_id"], revision=0)],
            status=status,
            checked_in_person=True,
        )
        assert client.post(base + "manual", headers=w, json=body).status_code == 200
    assert client.post(base + "finalize", headers=w).status_code == 200
    assert get(chief).json()["totals"]["rate"] == 50
    summary = client.get(overview + "?days=7", headers=admin).json()
    assert summary["corrections"] == 0 and summary["finalized"] == 1
    assert summary["blocks"][0]["rate"] == 50 and summary["totals"]["absent"] == 1
    assert "21CS001" not in str(summary)
    assert get(admin, hostel_id=world["b"]["id"]).json()["calls"] == []
    assert get(world["wb"], hostel_id=world["a"]["id"]).json()["calls"] == []
    assert get(w, start=day + timedelta(days=1), end=day + timedelta(days=1)).json()["calls"] == []
    assert "21CS001" not in get(w).text
    blocks = "/api/v1/hostels/" + world["a"]["id"] + "/blocks"
    block = client.get(blocks, headers=admin).json()[0]
    limited = login(client, admin, "report-limited", block_ids=[block["id"]])
    assert get(limited, block_id=block["id"]).json()["totals"]["entries"] == 2
    renamed = client.patch(
        blocks + "/" + block["id"], headers=admin, json={"name": "=1+1", "revision": block["revision"]}
    )
    assert renamed.status_code == 200
    result = client.get(path + ".xlsx", headers=w, params=params)
    assert "no-store" in result.headers["cache-control"]
    sheet = load_workbook(BytesIO(result.content)).active
    assert sheet["K4"].value == 50 and sheet["C4"].value == "=1+1"
    assert sheet["C4"].data_type == "s"
    assert (
        client.post(
            base + "roster/" + room["beds"][1]["student_id"],
            headers=admin,
            json=dict(status="leave", revision=1, reason="Reviewed"),
        ).status_code
        == 200
    )
    assert get(w).json()["totals"]["rate"] == 100
    student = {
        "Authorization": "Bearer " + student_login(client, "21CS001", Phone("reports")).json()["access_token"]
    }
    assert get(student).status_code == 403
    assert client.get(path + ".xlsx", headers=student, params=params).status_code == 403
