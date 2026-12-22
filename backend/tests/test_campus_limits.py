from app.db import SessionLocal
from app.lifecycle import hash_otp
from app.models import AuthLimit, now

from .conftest import Phone, student_login
from .test_attendance import open_for_student


def test_shared_network_still_limits_individual_phone(client, admin, world):
    call = open_for_student(client, admin, world)
    login = student_login(client, "21CS001", Phone("pilot"))
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    url = f"/api/v1/attendance/{call}/challenge"
    with SessionLocal.begin() as db:
        for bucket, count in (("source:testclient", 120), ("account:" + world["student"]["id"], 29)):
            db.add(AuthLimit(key=hash_otp("attendance-start", bucket), started=now(), count=count))
    assert client.post(url, headers=headers).status_code == 200
    assert client.post(url, headers=headers).status_code == 429
    assert client.post(url).status_code == 401
