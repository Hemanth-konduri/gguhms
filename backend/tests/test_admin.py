from .conftest import ADMIN_PASSWORD, Phone, student_login

API = "/api/v1"


def test_dashboard_counts_scoped(client, world, admin):
    phone = Phone("test-phone")
    assert student_login(client, "21CS001", phone).status_code == 200
    assert client.get(API + "/students?linked=true", headers=admin).json()["total"] == 1
    assert client.get(API + "/students?linked=false", headers=admin).json()["total"] == 0
    a, b = client.get(API + "/hostels", headers=admin).json()
    assert a["students"] == a["linked"] == 1
    assert b["students"] == b["linked"] == 0
    assert client.get(API + "/hostels", headers=world["wb"]).json() == [b]
    path = API + "/students/" + world["student"]["id"] + "/transfer"
    assert client.post(path, headers=admin, json={"hostel_id": a["id"]}).status_code == 400
    assert client.post(path, headers=admin, json={"hostel_id": b["id"]}).status_code == 200
    assert client.get(API + "/hostels", headers=world["wa"]).json()[0]["students"] == 0
    assert client.get(API + "/hostels", headers=world["wb"]).json()[0]["linked"] == 1


def test_password_change(client, admin):
    data = {"current_password": "wrong", "password": "replacement-password-1"}
    path = API + "/auth/password"
    assert client.post(path, headers=admin, json=data).status_code == 403
    data["current_password"] = ADMIN_PASSWORD
    assert client.post(path, headers=admin, json=data).status_code == 200
    assert client.get(API + "/auth/me", headers=admin).status_code == 401


def test_administration(client, world, admin):
    root = API + "/administration/"
    login = student_login(client, "21CS001", Phone("test-phone")).json()
    student = {"Authorization": "Bearer " + login["access_token"]}
    for endpoint in ("overview", "devices"):
        for headers in (world["wa"], student):
            assert client.get(root + endpoint, headers=headers).status_code == 403
    summary = client.get(root + "overview", headers=admin).json()
    assert summary["wardens"] == 2 and not summary["unassigned"]
    assert summary["sessions"] >= 4 and summary["samples"] == 0
    assert set(summary["activity"][0]) == {"id", "action", "actor", "at"}
    devices = root + "devices"
    data = client.get(devices + "?q=asha", headers=admin).json()
    assert data["total"] == 1
    row = data["items"][0]
    assert not {"device_uid", "public_key", "token_hash", "email"}.intersection(row)
    dev_summary = client.get(devices + "/summary", headers=admin).json()
    assert dev_summary["active_devices"] == 1
    assert dev_summary["android_active"] + dev_summary["ios_active"] == 1
    assert dev_summary["unlinked_students"] == 0
    assert client.get(devices + "?platform=ios", headers=admin).json()["total"] == 0
    assert client.get(devices + "?platform=android", headers=admin).json()["total"] == 1
    assert client.get(devices + "?hostel_id=" + world["b"]["id"], headers=admin).json()["total"] == 0
    assert not client.get(devices + "?offset=1", headers=admin).json()["items"]
    revoke = API + "/students/" + row["student_id"] + "/device/revoke?expected_device_id="
    assert client.post(revoke + row["student_id"], headers=admin).status_code == 409
    assert client.get(API + "/auth/me", headers=student).status_code == 200
    assert client.post(revoke + row["id"], headers=admin).status_code == 200
    assert client.get(API + "/auth/me", headers=student).status_code == 401
    assert client.get(devices + "?status=revoked", headers=admin).json()["total"] == 1
    assert client.get(devices, headers=admin).json()["total"] == 0


def test_student_history(client, world, admin):
    sid = world["student"]["id"]
    path = API + f"/students/{sid}/history"
    login = student_login(client, "21CS001", Phone("history-phone")).json()
    student_headers = {"Authorization": "Bearer " + login["access_token"]}

    assert client.get(path, headers=student_headers).status_code == 403
    assert client.get(path, headers=world["wb"]).status_code == 403

    assert (
        client.patch(API + f"/students/{sid}", headers=world["wa"], json={"phone": "9999988888"}).status_code
        == 200
    )
    assert client.post(API + f"/students/{sid}/device/revoke", headers=world["wa"]).status_code == 200

    res = client.get(path, headers=world["wa"])
    assert res.status_code == 200
    body = res.json()
    assert body["student_id"] == sid
    assert body["account_status"] == "active"
    assert body["active_sessions"] == 0
    assert body["registered_at"]
    assert len(body["devices"]) == 1
    dev = body["devices"][0]
    assert dev["status"] == "revoked"
    assert dev["revoked_at"] is not None
    assert not {"device_uid", "public_key", "key_alg"}.intersection(dev)

    actions = [ev["action"] for ev in body["events"]]
    assert "device.revoked" in actions
    assert "student.updated" in actions
    for ev in body["events"]:
        assert "ip" not in ev

    paged = client.get(path + "?limit=1&offset=0", headers=admin).json()
    assert paged["total_events"] == body["total_events"]
    assert len(paged["events"]) == 1


def test_staff_management_and_permissions(client, world, admin):
    # Permissions matrix is super_admin only
    assert client.get(API + "/staff/permissions", headers=world["wa"]).status_code == 403
    matrix = client.get(API + "/staff/permissions", headers=admin)
    assert matrix.status_code == 200
    assert any(r["area"] == "Staff & permissions" for r in matrix.json())
    rows = {r["area"]: r for r in matrix.json()}
    for area in ("Attendance corrections", "Absentee email settings"):
        assert rows[area]["warden"] == rows[area]["chief_warden"] == "No access"

    # List includes session counts and timestamps
    staff = client.get(API + "/staff", headers=admin).json()
    me = next(s for s in staff if s["role"] == "super_admin")
    wa = next(s for s in staff if s["role"] == "warden")
    assert me["active_sessions"] >= 1
    assert me["created_at"]

    # Self role change and disabling/downgrading last active super_admin are blocked
    assert client.patch(API + f"/staff/{me['id']}", headers=admin, json={"role": "warden"}).status_code == 400

    # Role change clears hostel assignments and revokes sessions
    res = client.patch(
        API + f"/staff/{wa['id']}",
        headers=admin,
        json={"role": "chief_warden", "categories": ["boys"], "access_revision": wa["access_revision"]},
    )
    assert res.status_code == 200
    updated = res.json()
    assert updated["role"] == "chief_warden"
    assert updated["hostel_ids"] == []
    assert updated["active_sessions"] == 0
    assert client.get(API + "/auth/me", headers=world["wa"]).status_code == 401

    # Explicit session revoke endpoint and activity endpoint work
    assert client.post(API + f"/staff/{wa['id']}/sessions/revoke", headers=admin).status_code == 200
    activity = client.get(API + f"/staff/{wa['id']}/activity", headers=admin)
    assert activity.status_code == 200
    actions = [i["action"] for i in activity.json()["items"]]
    assert "staff.updated" in actions
    assert "staff.sessions_revoked" in actions


def test_security_center_and_audit_search(client, world, admin):
    # Restricted to super_admin
    for path in ("/audit-log/security", "/audit-log/search", "/audit-log/export"):
        assert client.get(API + path, headers=world["wa"]).status_code == 403

    sec = client.get(API + "/audit-log/security", headers=admin)
    assert sec.status_code == 200
    body = sec.json()
    assert body["active_sessions"] >= 1
    assert body["staff_sessions"] + body["student_sessions"] == body["active_sessions"]
    assert isinstance(body["top_actions_7d"], list)

    search = client.get(API + "/audit-log/search?entity=user&limit=5", headers=admin)
    assert search.status_code == 200
    data = search.json()
    assert "total" in data and isinstance(data["items"], list)

    csv_res = client.get(API + "/audit-log/export", headers=admin)
    assert csv_res.status_code == 200
    assert csv_res.headers["content-type"].startswith("text/csv")
    assert csv_res.text.startswith("id,at,action,actor_name,actor_id,entity,entity_id,ip")


def test_system_health(client, world, admin, monkeypatch):
    from app.routers import administration

    assert client.get(API + "/administration/system-health", headers=world["wa"]).status_code == 403
    res = client.get(API + "/administration/system-health", headers=admin)
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "warn"  # test environment exposes development OTPs
    assert body["checks"][1]["status"] == "ok"
    monkeypatch.setattr(administration, "REVISION", "0019")
    mismatch = client.get(API + "/administration/system-health", headers=admin).json()
    assert mismatch["checks"][1]["status"] == "warn"
    assert body["schema_revision"] == "0020" and body["rooms_enabled"]
    assert body["db_latency_ms"] >= 0
    assert isinstance(body["checks"], list) and len(body["checks"]) == 5
    # Ensure no secrets are ever leaked
    serialized = str(body)
    assert "jwt_secret" not in serialized and "otp_secret" not in serialized
    assert "smtp_password" not in serialized and "database_url" not in serialized


def test_global_search(client, world, admin):
    assert client.get(API + "/administration/search?q=asha", headers=world["wa"]).status_code == 403
    res = client.get(API + "/administration/search?q=21CS001", headers=admin)
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"students", "hostels", "staff", "devices"}
    assert len(body["students"]) == 1
    assert body["students"][0]["roll_number"] == "21CS001"


def test_phase2b7_dashboards(client, world, admin):
    overview = client.get(API + "/administration/overview", headers=admin)
    assert overview.status_code == 200
    data = overview.json()
    for field in (
        "boys_hostels",
        "girls_hostels",
        "blocks_active",
        "floors_active",
        "rooms_total",
        "capacity_total",
        "occupied_beds",
        "unassigned_students",
        "active_coverage",
        "scheduled_coverage",
        "location_ready_blocks",
        "location_total_blocks",
    ):
        assert field in data

    # Scoped dashboard works for super_admin and wardens
    admin_dash = client.get(API + "/hostels/dashboard", headers=admin)
    assert admin_dash.status_code == 200
    assert "by_category" in admin_dash.json()
    wa_dash = client.get(API + "/hostels/dashboard", headers=world["wa"])
    assert wa_dash.status_code == 200
    assert "active_coverage" in wa_dash.json()


def test_concurrent_admin_changes(client, admin):
    from concurrent.futures import ThreadPoolExecutor

    from .conftest import staff_login

    url = API + "/staff"
    other = {
        "name": "Other",
        "role": "super_admin",
        "email": "other@test.edu",
        "password": "other-password-1",
        "hostel_ids": [],
    }
    first_id = client.get(url, headers=admin).json()[0]["id"]
    added = client.post(url, headers=admin, json=other)
    assert added.status_code == 201
    second = staff_login(client, other["email"], other["password"])

    def change(args):
        headers, uid = args
        return client.patch(url + "/" + uid, headers=headers, json={"status": "disabled"}).status_code

    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(change, [(admin, added.json()["id"]), (second, first_id)]))
    assert 200 in codes and (401 in codes or 403 in codes)
    winner = next(h for h in [admin, second] if client.get(API + "/auth/me", headers=h).status_code == 200)
    assert sum(s["status"] == "active" for s in client.get(url, headers=winner).json()) == 1


def test_device_summary_and_audit_edges(client, admin, world):
    from app.routers.audit_log import _safe_csv

    path = API + "/administration/devices"
    assert client.get(path + "/summary", headers=world["wa"]).status_code == 403
    assert client.get(path + "/summary", headers=admin).json()["unlinked_students"] == 1
    assert student_login(client, "21CS001", Phone("summary-phone")).status_code == 200
    assert client.get(path + "/summary", headers=admin).json()["android_active"] == 1
    assert client.get(path + "?platform=ios", headers=admin).json()["total"] == 0
    assert client.get(path + "?platform=android", headers=admin).json()["total"] == 1
    for endpoint in ("search", "export"):
        url = API + "/audit-log/" + endpoint
        assert client.get(url + "?date_from=2025-04-30&date_to=2025-04-01", headers=admin).status_code == 400
        assert client.get(url + "?date_to=9999-12-31", headers=admin).status_code == 200
    for value in ["   =1+1", "\n@name", "\tfoo", "+123", "-1"]:
        assert _safe_csv(value).startswith("'")


def test_staff_assignment_history(client, admin, world):
    url = API + "/staff"
    wa = next(s for s in client.get(url, headers=admin).json() if s["email"] == "wa@test.edu")
    assert (
        client.patch(
            url + "/" + wa["id"],
            headers=admin,
            json={"hostel_ids": [world["b"]["id"]], "access_revision": wa["access_revision"]},
        ).status_code
        == 200
    )
    entry = client.get(API + "/audit-log?action=staff.updated", headers=admin).json()[0]
    assert entry["before"]["hostel_ids"] == [world["a"]["id"]]
    assert entry["after"]["hostel_ids"] == [world["b"]["id"]]
