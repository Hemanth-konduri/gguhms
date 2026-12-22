"""L3 tests: Gate Security least-privilege access, QR tampering protection, OUT/IN transitions and late return."""

from datetime import datetime, timedelta, timezone

from .conftest import Phone, staff_login, student_login

LEAVES = "/api/v1/leaves"
GATE = "/api/v1/gate"


def test_gate_security_least_privilege_and_lifecycle(client, admin, world, monkeypatch):
    pw = "gate-secret-789"
    created = client.post(
        "/api/v1/staff",
        headers=admin,
        json={"role": "gate_security", "name": "Main Gate Guard", "email": "gate@test.edu", "password": pw},
    )
    assert created.status_code == 201, created.text
    assert any(
        item["id"] == created.json()["id"] for item in client.get("/api/v1/staff", headers=admin).json()
    )
    guard = staff_login(client, "gate@test.edu", pw)

    # Gate security is BLOCKED from all staff/admin endpoints
    for path in ("/api/v1/students", "/api/v1/hostels", "/api/v1/staff", "/api/v1/audit-log"):
        assert client.get(path, headers=guard).status_code == 403

    # Warden/Student are BLOCKED from gate endpoints
    assert client.get(GATE + "/active", headers=world["wa"]).status_code == 403

    # Student submits, warden verifies parent & approves
    tok = student_login(client, "21CS001", Phone("gate-phone")).json()["access_token"]
    student = {"Authorization": "Bearer " + tok}
    now = datetime.now(timezone.utc)
    dep = now + timedelta(minutes=5)
    ret = dep + timedelta(hours=4)

    req = client.post(
        LEAVES + "/requests",
        headers=student,
        json={
            "kind": "home_leave",
            "departure_at": dep.isoformat(),
            "expected_return_at": ret.isoformat(),
            "destination": "Secret Home Address",
            "reason": "Private Reason",
        },
    ).json()
    rid = req["id"]

    pv = client.post(
        f"{LEAVES}/requests/{rid}/parent-verify",
        headers=world["wa"],
        json={"expected_revision": 1, "verified": True},
    ).json()
    approved = client.post(
        f"{LEAVES}/requests/{rid}/decision",
        headers=world["wa"],
        json={"expected_revision": pv["revision"], "approve": True},
    ).json()
    qr = client.get(f"{LEAVES}/requests/{rid}/qr", headers=student).json()["qr_token"]

    # Lookup by QR token returns ONLY minimal guard view (NO destination, reason, parent details)
    hits = client.post(f"{GATE}/lookup", json={"q": qr}, headers=guard)
    assert hits.status_code == 200
    view = hits.json()[0]
    assert view["pass_code"] == approved["pass_code"]
    assert not {"destination", "reason", "parent_phone", "parent_name", "email"}.intersection(view)

    # Tampered QR token is rejected on checkout
    bad = client.post(
        f"{GATE}/passes/{rid}/checkout",
        headers=guard,
        json={"expected_revision": view["revision"], "qr_token": qr + "tampered"},
    )
    assert bad.status_code == 403

    assert (
        client.post(
            f"{GATE}/passes/{rid}/checkout", headers=guard, json={"expected_revision": view["revision"]}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{GATE}/passes/{rid}/checkout",
            headers=guard,
            json={"expected_revision": view["revision"], "checked_id": True},
        ).status_code
        == 409
    )
    from app.routers import gate

    monkeypatch.setattr(gate, "now", lambda: dep)
    # Valid checkout
    out = client.post(
        f"{GATE}/passes/{rid}/checkout",
        headers=guard,
        json={"expected_revision": view["revision"], "qr_token": qr},
    )
    assert out.status_code == 200
    assert out.json()["status"] == "out"

    # Double checkout rejected
    assert (
        client.post(
            f"{GATE}/passes/{rid}/checkout",
            headers=guard,
            json={"expected_revision": out.json()["revision"]},
        ).status_code
        == 409
    )

    monkeypatch.setattr(gate, "now", lambda: ret + timedelta(minutes=1))
    # Valid checkin
    back = client.post(
        f"{GATE}/passes/{rid}/checkin",
        headers=guard,
        json={"expected_revision": out.json()["revision"], "qr_token": qr},
    )
    assert back.status_code == 200
    assert back.json()["status"] == "returned" and back.json()["late_return"]
    assert client.post(f"{GATE}/lookup", headers=guard, json={"q": qr}).json() == []
