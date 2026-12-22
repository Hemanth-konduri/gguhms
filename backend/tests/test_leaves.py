"""L2 tests: Outing release windows, Chief>Warden hierarchy, mandatory parent verification and QR pass."""

from datetime import datetime, timedelta, timezone

from .conftest import Phone, staff_login, student_login

API = "/api/v1/leaves"


def test_outing_hierarchy_release_and_change_requests(client, admin, world):
    # Create a Boys Chief Warden
    pw = "chief-secret-456"
    assert (
        client.post(
            "/api/v1/staff",
            headers=admin,
            json={
                "name": "Boys Chief",
                "email": "chiefboys@test.edu",
                "role": "chief_warden",
                "password": pw,
                "categories": ["boys"],
            },
        ).status_code
        == 201
    )
    chief = staff_login(client, "chiefboys@test.edu", pw)
    student_tok = student_login(client, "21CS001", Phone("outing-phone")).json()["access_token"]
    student = {"Authorization": "Bearer " + student_tok}

    now = datetime.now(timezone.utc)
    starts = now + timedelta(days=3, hours=1)
    sunday = starts.astimezone(timezone(timedelta(hours=5, minutes=30))).date()
    ends = starts + timedelta(hours=8)
    future_release = now + timedelta(days=1)

    # Chief schedules a future-released Sunday outing for boys
    w = client.post(
        API + "/outings",
        headers=chief,
        json={
            "category": "boys",
            "outing_date": str(sunday),
            "starts_at": starts.isoformat(),
            "ends_at": ends.isoformat(),
            "release_at": future_release.isoformat(),
            "repeat_weekly": True,
        },
    )
    assert w.status_code == 201, w.text
    wid = w.json()["id"]

    # Student MUST NOT see unreleased outing
    assert client.get(API + "/outings", headers=student).json() == []

    # Warden CANNOT create duplicate outing inside that category/date
    dup = client.post(
        API + "/outings",
        headers=world["wa"],
        json={
            "hostel_id": world["a"]["id"],
            "outing_date": str(sunday),
            "starts_at": starts.isoformat(),
            "ends_at": ends.isoformat(),
        },
    )
    assert dup.status_code == 409
    assert dup.json()["detail"]["code"] == "CHIEF_WINDOW_EXISTS"

    # Warden CANNOT edit/cancel Chief-owned outing directly
    blocked = client.patch(
        f"{API}/outings/{wid}",
        headers=world["wa"],
        json={"expected_revision": 1, "status": "cancelled"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "CHIEF_OWNED_WINDOW"

    assert (
        client.post(
            f"{API}/outings/{wid}/change-requests",
            headers=world["wb"],
            json={"request_type": "cancel", "reason": "outside scope"},
        ).status_code
        == 403
    )
    # Warden submits a change request instead
    cr = client.post(
        f"{API}/outings/{wid}/change-requests",
        headers=world["wa"],
        json={"request_type": "cancel", "reason": "Internal exam rescheduled"},
    )
    assert cr.status_code == 201
    cr_id = cr.json()["id"]

    # Chief approves change request -> window becomes cancelled
    dec = client.post(
        f"{API}/outings/change-requests/{cr_id}/decision",
        headers=chief,
        json={"approve": True, "note": "Approved"},
    )
    assert dec.status_code == 200
    assert dec.json()["window_status"] == "cancelled"


def test_mandatory_parent_verification_and_qr_pass(client, admin, world):
    student_tok = student_login(client, "21CS001", Phone("leave-phone")).json()["access_token"]
    student = {"Authorization": "Bearer " + student_tok}

    now = datetime.now(timezone.utc)
    dep = now + timedelta(hours=2)
    ret = dep + timedelta(days=2)

    created = client.post(
        API + "/requests",
        headers=student,
        json={
            "kind": "home_leave",
            "departure_at": dep.isoformat(),
            "expected_return_at": ret.isoformat(),
            "destination": "Rajahmundry",
            "reason": "Family function",
        },
    )
    assert created.status_code == 201, created.text
    rid = created.json()["id"]

    # Out-of-scope warden blocked
    assert (
        client.post(
            f"{API}/requests/{rid}/parent-verify",
            headers=world["wb"],
            json={"expected_revision": 1, "verified": True},
        ).status_code
        == 403
    )

    # Approving WITHOUT parent verification fails
    denied = client.post(
        f"{API}/requests/{rid}/decision",
        headers=world["wa"],
        json={"expected_revision": 1, "approve": True},
    )
    assert denied.status_code == 409
    assert denied.json()["detail"]["code"] == "PARENT_VERIFICATION_REQUIRED"

    # Parent call verified YES -> approve succeeds and issues QR token
    pv = client.post(
        f"{API}/requests/{rid}/parent-verify",
        headers=world["wa"],
        json={"expected_revision": 1, "verified": True, "note": "Mother confirmed"},
    )
    assert pv.status_code == 200
    rev = pv.json()["revision"]

    ok = client.post(
        f"{API}/requests/{rid}/decision",
        headers=world["wa"],
        json={"expected_revision": rev, "approve": True},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "approved"

    qr = client.get(f"{API}/requests/{rid}/qr", headers=student)
    assert qr.status_code == 200
    assert qr.json()["qr_token"].startswith(ok.json()["pass_code"] + ".")
