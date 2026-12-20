import io

from openpyxl import Workbook

from .conftest import ADMIN_EMAIL, ADMIN_PASSWORD, Phone, staff_login, student_login

API = "/api/v1"


# ---- staff login ------------------------------------------------------------
def test_staff_needs_password_and_otp(client):
    r = client.post(f"{API}/auth/otp/request", json={"identifier": ADMIN_EMAIL, "password": "wrong-password"})
    assert r.status_code == 401
    r = client.post(f"{API}/auth/otp/request", json={"identifier": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    otp = r.json()["dev_otp"]
    wrong = "000000" if otp != "000000" else "111111"
    assert client.post(f"{API}/auth/otp/verify", json={"identifier": ADMIN_EMAIL, "otp": wrong}).status_code == 401
    assert client.post(f"{API}/auth/otp/verify", json={"identifier": ADMIN_EMAIL, "otp": otp}).status_code == 200
    # a code works once
    assert client.post(f"{API}/auth/otp/verify", json={"identifier": ADMIN_EMAIL, "otp": otp}).status_code == 401


def test_unknown_user_is_not_revealed(client):
    r = client.post(f"{API}/auth/otp/request", json={"identifier": "NOSUCHROLL"})
    assert r.status_code == 200 and "dev_otp" not in r.json()


def test_otp_locks_after_wrong_attempts(client):
    otp = client.post(f"{API}/auth/otp/request",
                      json={"identifier": ADMIN_EMAIL, "password": ADMIN_PASSWORD}).json()["dev_otp"]
    wrong = "000000" if otp != "000000" else "111111"
    for _ in range(5):
        assert client.post(f"{API}/auth/otp/verify", json={"identifier": ADMIN_EMAIL, "otp": wrong}).status_code == 401
    assert client.post(f"{API}/auth/otp/verify", json={"identifier": ADMIN_EMAIL, "otp": otp}).status_code == 429


def test_refresh_token_rotates(client):
    otp = client.post(f"{API}/auth/otp/request",
                      json={"identifier": ADMIN_EMAIL, "password": ADMIN_PASSWORD}).json()["dev_otp"]
    tokens = client.post(f"{API}/auth/otp/verify", json={"identifier": ADMIN_EMAIL, "otp": otp}).json()
    r = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401


# ---- roles and hostel scope ---------------------------------------------------
def test_requests_without_login_are_refused(client):
    assert client.get(f"{API}/students").status_code == 401
    assert client.get(f"{API}/hostels").status_code == 401


def test_warden_is_limited_to_own_hostel(client, world):
    sid = world["student"]["id"]
    assert client.get(f"{API}/students", headers=world["wa"]).json()["total"] == 1
    assert client.get(f"{API}/students", headers=world["wb"]).json()["total"] == 0
    assert client.get(f"{API}/students/{sid}", headers=world["wb"]).status_code == 403
    assert client.patch(f"{API}/students/{sid}", headers=world["wb"], json={"room": "999"}).status_code == 403
    r = client.post(f"{API}/students", headers=world["wb"], json={
        "name": "X", "roll_number": "21CS999", "email": "x@test.edu", "hostel_id": world["a"]["id"]})
    assert r.status_code == 403
    assert [h["code"] for h in client.get(f"{API}/hostels", headers=world["wa"]).json()] == ["BH1"]


def test_warden_cannot_do_admin_actions(client, world):
    assert client.post(f"{API}/hostels", headers=world["wa"], json={"code": "X", "name": "X"}).status_code == 403
    assert client.get(f"{API}/staff", headers=world["wa"]).status_code == 403
    assert client.get(f"{API}/audit-log", headers=world["wa"]).status_code == 403


def test_chief_warden_is_read_only(client, admin, world):
    client.post(f"{API}/staff", headers=admin, json={
        "name": "Chief", "email": "chief@test.edu", "role": "chief_warden", "categories":["boys"], "password": "chief-password-1"})
    chief = staff_login(client, "chief@test.edu", "chief-password-1")
    assert client.get(f"{API}/students", headers=chief).json()["total"] == 1
    r = client.post(f"{API}/students", headers=chief, json={
        "name": "X", "roll_number": "21CS998", "email": "y@test.edu", "hostel_id": world["a"]["id"]})
    assert r.status_code == 403


def test_duplicate_roll_number_is_refused(client, world):
    r = client.post(f"{API}/students", headers=world["wa"], json={
        "name": "Copy", "roll_number": "21CS001", "email": "copy@test.edu", "hostel_id": world["a"]["id"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_EXISTS"


# ---- students and device binding ----------------------------------------------
def test_student_login_binds_one_phone(client, world):
    phone = Phone("phone-1")
    r = student_login(client, "21CS001", phone)
    assert r.status_code == 200, r.text
    headers = {"Authorization": "Bearer " + r.json()["access_token"]}
    me = client.get(f"{API}/auth/me", headers=headers).json()
    assert me["role"] == "student" and me["student"]["roll_number"] == "21CS001"
    # students cannot read other records
    assert client.get(f"{API}/students", headers=headers).status_code == 403
    # same phone can log in again
    assert student_login(client, "21CS001", phone).status_code == 200
    sid = world["student"]["id"]
    assert client.get(f"{API}/students/{sid}", headers=world["wa"]).json()["device_bound"] is True


def test_student_login_without_app_or_with_bad_signature_fails(client, world):
    otp = client.post(f"{API}/auth/otp/request", json={"identifier": "21CS001"}).json()["dev_otp"]
    r = client.post(f"{API}/auth/otp/verify", json={"identifier": "21CS001", "otp": otp})
    assert r.json()["detail"]["code"] == "DEVICE_REQUIRED"
    proof = Phone("phone-x").proof("21CS001", otp)
    proof["signature"] = Phone("phone-y").proof("21CS001", otp)["signature"]  # signed by a different key
    r = client.post(f"{API}/auth/otp/verify", json={"identifier": "21CS001", "otp": otp, "device": proof})
    assert r.json()["detail"]["code"] == "DEVICE_PROOF_INVALID"


def test_second_phone_needs_warden_approval(client, world):
    old, new = Phone("old-phone"), Phone("new-phone")
    old_tokens = student_login(client, "21CS001", old).json()
    old_headers = {"Authorization": "Bearer " + old_tokens["access_token"]}

    r = student_login(client, "21CS001", new)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DEVICE_CHANGE_PENDING"
    # the old phone keeps working until the warden decides
    assert client.get(f"{API}/auth/me", headers=old_headers).status_code == 200

    # the other hostel's warden neither sees nor can decide the request
    assert client.get(f"{API}/device-change-requests", headers=world["wb"]).json() == []
    pending = client.get(f"{API}/device-change-requests", headers=world["wa"]).json()
    assert len(pending) == 1
    rid = pending[0]["id"]
    assert client.post(f"{API}/device-change-requests/{rid}/decision", headers=world["wb"],
                       json={"approve": True}).status_code == 403
    r = client.post(f"{API}/device-change-requests/{rid}/decision", headers=world["wa"],
                    json={"approve": True, "note": "Phone replaced, ID card checked"})
    assert r.status_code == 200 and r.json()["status"] == "approved"

    # new phone works; old phone is cut off, including its refresh token
    assert student_login(client, "21CS001", new).status_code == 200
    assert client.get(f"{API}/auth/me", headers=old_headers).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": old_tokens["refresh_token"]}).status_code == 401
    assert student_login(client, "21CS001", old).status_code == 409


def test_rejected_phone_change_keeps_old_phone(client, world):
    old, new = Phone("old-phone"), Phone("new-phone")
    student_login(client, "21CS001", old)
    student_login(client, "21CS001", new)
    rid = client.get(f"{API}/device-change-requests", headers=world["wa"]).json()[0]["id"]
    client.post(f"{API}/device-change-requests/{rid}/decision", headers=world["wa"], json={"approve": False})
    assert student_login(client, "21CS001", old).status_code == 200


def test_exited_student_cannot_log_in(client, world):
    phone = Phone("phone-1")
    tokens = student_login(client, "21CS001", phone).json()
    sid = world["student"]["id"]
    assert client.post(f"{API}/students/{sid}/exit", headers=world["wa"]).json()["left_on"] is not None
    headers = {"Authorization": "Bearer " + tokens["access_token"]}
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401
    assert "dev_otp" not in client.post(f"{API}/auth/otp/request", json={"identifier": "21CS001"}).json()
    assert client.get(f"{API}/students", headers=world["wa"]).json()["total"] == 0


# ---- Excel import ---------------------------------------------------------------
def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    ws.append(["roll_number", "name", "email", "phone", "date_of_birth", "hostel_code", "block", "room",
               "parent_name", "parent_phone"])
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_import_reports_bad_rows(client, world):
    data = _xlsx([
        ["21CS002", "Ravi Kumar", "21cs002@test.edu", 9000000002, "2004-01-02", "BH1", "A", 102, "Parent", 9000000003],
        ["21CS001", "Duplicate", "dup@test.edu", None, None, "BH1", "A", 103, None, None],       # roll exists
        ["21CS003", "Wrong Hostel", "21cs003@test.edu", None, None, "GH1", "A", 104, None, None],  # not warden A's
        ["21CS004", "Bad Email", "not-an-email", None, None, "BH1", "A", 105, None, None],
        ["21CS005", "No Such Hostel", "21cs005@test.edu", None, None, "ZZ9", "A", 106, None, None],
    ])
    r = client.post(f"{API}/students/import", headers=world["wa"],
                    files={"file": ("students.xlsx", data, "application/octet-stream")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] == 1
    assert [e["row"] for e in body["errors"]] == [3, 4, 5, 6]
    page = client.get(f"{API}/students", headers=world["wa"], params={"q": "ravi"}).json()
    assert page["total"] == 1 and page["items"][0]["room"] == "102" and page["items"][0]["phone"] == "9000000002"


def test_import_template_downloads(client, world):
    r = client.get(f"{API}/students/import/template", headers=world["wa"])
    assert r.status_code == 200 and r.content[:2] == b"PK"


# ---- audit ------------------------------------------------------------------------
def test_actions_are_audited(client, admin, world):
    sid = world["student"]["id"]
    client.patch(f"{API}/students/{sid}", headers=world["wa"], json={"room": "202"})
    actions = [a["action"] for a in client.get(f"{API}/audit-log", headers=admin).json()]
    for expected in ("hostel.created", "staff.created", "student.created", "student.updated", "auth.login"):
        assert expected in actions
    entry = client.get(f"{API}/audit-log", headers=admin, params={"action": "student.updated"}).json()[0]
    assert entry["before"] == {"room": "101"} and entry["after"] == {"room": "202"}
