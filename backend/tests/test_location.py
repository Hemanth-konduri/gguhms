import base64
import time
from concurrent.futures import ThreadPoolExecutor

from .conftest import Phone, student_login

ROOT = "/api/v1/location"
AP = "10:22:33:44:55:66"


def policy(offset=0):
    return {
        "polygon": [
            {"lat": lat, "lng": lng + offset}
            for lat, lng in [(17, 81), (17, 81.001), (17.001, 81.001), (17.001, 81)]
        ],
        "max_accuracy_m": 12,
        "max_age_s": 20,
        "bssids": [AP],
        "expected_version": 0,
    }


def test_rules(client, admin, world):
    url = ROOT + "/rules/" + world["a"]["id"]
    assert client.get(url, headers=world["wb"]).status_code == 403
    assert client.post(url, headers=world["wa"], json=policy()).status_code == 403
    for bad in [["02:00:00:00:00:00"], [AP, AP], ["ff:ff:ff:ff:ff:ff"], []]:
        assert client.post(url, headers=admin, json={**policy(), "bssids": bad}).status_code == 422
    invalid = policy()
    invalid["polygon"][1], invalid["polygon"][2] = invalid["polygon"][2], invalid["polygon"][1]
    assert client.post(url, headers=admin, json=invalid).status_code == 422
    assert client.post(url, headers=admin, json=policy()).status_code == 201
    assert client.post(url, headers=admin, json=policy()).status_code == 409
    other = ROOT + "/rules/" + world["b"]["id"]
    assert client.post(other, headers=admin, json=policy(0.003)).status_code == 409
    assert (
        client.post(
            other, headers=admin, json={**policy(0.0005), "bssids": ["10:22:33:44:55:77"]}
        ).status_code
        == 409
    )
    assert (
        client.post(
            other, headers=admin, json={**policy(0.0012), "bssids": ["10:22:33:44:55:77"]}
        ).status_code
        == 201
    )
    assert client.post(url + "/suspend?version=1", headers=admin).status_code == 200
    rows = client.get(url, headers=world["wa"]).json()["versions"]
    assert [r["enabled"] for r in rows] == [False, True]


def test_checks(client, admin, world):
    phone = Phone("student-phone")
    headers = {"Authorization": "Bearer " + student_login(client, "21CS001", phone).json()["access_token"]}
    rules = ROOT + "/rules/" + world["a"]["id"]
    assert client.get(rules, headers=headers).status_code == 403

    def challenge():
        return client.post(ROOT + "/challenge", headers=headers, json={})

    assert challenge().status_code == 409
    assert client.post(rules, headers=admin, json=policy()).status_code == 201

    def body(**kw):
        nonce = challenge().json()["nonce"]
        fix = dict(
            nonce=nonce,
            lat_e7=170005000,
            lng_e7=810005000,
            accuracy_mm=4000,
            timestamp_ms=int(time.time() * 1000),
            mock=False,
            bssid=AP,
        )
        fix.update(kw)
        message = "location-v1|" + "|".join(
            str(int(v)) if isinstance(v, bool) else str(v or "-") for v in fix.values()
        )
        fix["signature"] = base64.b64encode(phone.key.sign(message.encode())).decode()
        return fix

    def submit(data):
        return client.post(ROOT + "/verify", headers=headers, json=data)

    for values, reason in [
        ({"mock": True}, "MOCK_LOCATION"),
        ({"accuracy_mm": 20000}, "LOW_ACCURACY"),
        ({"lat_e7": 170000000}, "BOUNDARY_UNCERTAIN"),
        ({"lng_e7": 810015000}, "OUTSIDE"),
        ({"timestamp_ms": 1000}, "STALE_FIX"),
        ({"timestamp_ms": int(time.time() * 1000) + 60000}, "STALE_FIX"),
        ({"bssid": None}, "WIFI_UNAVAILABLE"),
        ({"bssid": "10:22:33:44:55:77"}, "WIFI_MISMATCH"),
    ]:
        result = submit(body(**values)).json()
        assert result["result"] != "pass" and result["reason"] == reason
    valid = body()
    assert submit({**valid, "accuracy_mm": 1}).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(submit, [valid, valid]))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert next(r.json() for r in results if r.status_code == 200) == {
        "result": "pass",
        "reason": "VERIFIED",
        "version": 1,
    }
    previous = body()
    assert client.post(rules, headers=admin, json={**policy(), "expected_version": 1}).status_code == 201
    assert submit(previous).status_code == 409
    assert client.post(rules + "/suspend?version=2", headers=admin).status_code == 200
    assert challenge().status_code == 409
    log = client.get("/api/v1/audit-log?action=location.checked", headers=admin).json()
    assert len(log) == 9 and all(set(r["after"]) == {"result", "reason", "version"} for r in log)


def test_block_rules_and_student_checks(client, admin, world):
    from .test_staff_scope import login

    hid = world["a"]["id"]
    root = ROOT + "/rules/" + hid
    student_path = "/api/v1/students/" + world["student"]["id"]
    assert client.post(root, headers=admin, json=policy()).status_code == 201
    ids = {}
    for code in ("A", "B"):
        r = client.post(f"/api/v1/hostels/{hid}/blocks", headers=admin, json={"code": code, "name": code})
        assert r.status_code == 201
        ids[code] = r.json()["id"]
    a, b = (root + "?block_id=" + ids[code] for code in ("A", "B"))
    phone = Phone("block-check")
    token = student_login(client, "21CS001", phone).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}

    def start():
        return client.post(ROOT + "/challenge", headers=headers, json={})

    assert start().status_code == 409
    assert client.post(root, headers=admin, json=policy()).status_code == 409
    assert client.post(a, headers=admin, json=policy()).status_code == 201
    assert client.post(b, headers=admin, json=policy(0.003)).json()["detail"]["code"] == "SHARED_AP"
    b_ap = "10:22:33:44:55:77"
    assert (
        client.post(b, headers=admin, json=policy(0.0005) | {"bssids": [b_ap]}).json()["detail"]["code"]
        == "OVERLAP"
    )
    assert client.post(b, headers=admin, json=policy(0.003) | {"bssids": [b_ap]}).status_code == 201

    own = login(client, admin, "block-only", block_ids=[ids["A"]])
    assert client.get(a, headers=own).status_code == 200
    assert client.get(b, headers=own).status_code == 403
    assert client.get(root, headers=own).status_code == 403
    assert client.get(a, headers=world["wb"]).status_code == 403
    assert client.get(a, headers=headers).status_code == 403
    assert client.post(a, headers=own, json=policy()).status_code == 403

    def check(nonce, lng, ap):
        data = dict(
            nonce=nonce,
            lat_e7=170005000,
            lng_e7=lng,
            accuracy_mm=4000,
            timestamp_ms=int(time.time() * 1000),
            mock=False,
            bssid=ap,
        )
        message = "location-v1|" + "|".join(
            str(int(v)) if isinstance(v, bool) else str(v) for v in data.values()
        )
        data["signature"] = base64.b64encode(phone.key.sign(message.encode())).decode()
        return client.post(ROOT + "/verify", headers=headers, json=data)

    assert check(start().json()["nonce"], 810005000, AP).json()["result"] == "pass"
    assert check(start().json()["nonce"], 810005000, b_ap).json()["reason"] == "WIFI_MISMATCH"
    assert check(start().json()["nonce"], 810035000, b_ap).json()["reason"] == "OUTSIDE"
    nonce = start().json()["nonce"]
    for code in ("B", "A", "B"):
        assert client.patch(student_path, headers=admin, json={"block": code}).status_code == 200
    assert check(nonce, 810035000, b_ap).status_code == 409
    assert check(start().json()["nonce"], 810035000, b_ap).json()["result"] == "pass"
    assert (
        client.post(root + "/suspend?block_id=" + ids["B"] + "&version=1", headers=admin).status_code == 200
    )
    assert start().status_code == 409
    assert client.get(a, headers=admin).json()["versions"][0]["enabled"]
    from sqlalchemy import text

    from app.db import SessionLocal

    with SessionLocal() as db:
        assert not db.scalar(
            text("select has_table_privilege('block_location_rules','UPDATE,DELETE,TRUNCATE')")
        )
