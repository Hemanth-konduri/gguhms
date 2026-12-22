from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from app import absence
from app.models import now

from .test_attendance import open_for_student
from .test_staff_scope import login

URL = "/api/v1/absence-mail"


def setup(client, admin, world, groups, delay=0):
    assert (
        client.post(URL, headers=admin, json=dict(revision=0, recipients=groups, delay=delay)).status_code
        == 200
    )
    call = open_for_student(client, admin, world, second=True)
    base = f"/api/v1/attendance/{call}/"
    room = client.get(base + "rooms", headers=admin).json()["rooms"][0]
    for bed, status in zip(room["beds"], ["absent", "present"], strict=True):
        body = dict(
            targets=[dict(student_id=bed["student_id"], revision=0)],
            room_id=room["id"],
            checked_in_person=True,
            status=status,
        )
        assert client.post(base + "manual", headers=admin, json=body).status_code == 200
    assert client.get(URL + "/history", headers=admin).json()["items"] == []
    assert client.post(base + "finalize", headers=world["wa"]).status_code == 200
    assert client.post(base + "finalize", headers=admin).status_code == 409
    return base


def test_choices(client, admin, world, monkeypatch):
    sid = world["student"]["id"]
    contact = URL + "/guardian/" + sid
    chief = login(client, admin, "chief-email", "chief_warden", categories=["boys"])
    assert client.get(URL, headers=admin).json()["recipients"] == []
    for headers in [world["wa"], chief]:
        for path in [URL, contact, URL + "/history"]:
            assert client.get(path, headers=headers).status_code == 403
        assert (
            client.post(URL, headers=headers, json=dict(revision=0, recipients=[], delay=0)).status_code
            == 403
        )
    payload = dict(email="guardian@test.edu", revision=0, authorized=False)
    assert client.post(contact, headers=admin, json=payload).status_code == 422
    assert client.post(contact, headers=admin, json={**payload, "authorized": True}).status_code == 200
    setup(client, admin, world, ["student", "guardian", "warden", "chief_warden", "super_admin"], 10)
    assert client.post(URL, headers=admin, json=dict(revision=0, recipients=[], delay=0)).status_code == 409
    sent = []
    monkeypatch.setattr(absence.notify, "deliver", lambda *args: sent.append(args))
    absence.sweep()
    assert not sent
    monkeypatch.setattr(absence, "now", lambda: now() + timedelta(minutes=11))
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: absence.sweep(), range(2)))
    assert len(sent) == len({a for a, _, _ in sent}) == 5
    assert {"21cs001@test.edu", "guardian@test.edu", "wa@test.edu"} <= {a for a, _, _ in sent}
    assert all(a not in ("wb@test.edu", "second@test.edu") for a, _, _ in sent)
    history = client.get(URL + "/history", headers=admin)
    assert history.json()["counts"] == {"accepted": 5}
    assert len(history.json()["items"]) == 5
    assert "@test.edu" not in history.text


def test_correction(client, admin, world, monkeypatch):
    path = setup(client, admin, world, ["student", "guardian", "warden"])
    sent = []
    monkeypatch.setattr(absence.notify, "deliver", lambda *args: sent.append(args))
    assert (
        client.post(
            path + "roster/" + world["student"]["id"],
            headers=admin,
            json=dict(status="present", revision=1, reason="Corrected"),
        ).status_code
        == 200
    )
    absence.sweep()
    assert not sent
    assert client.get(URL + "/history", headers=admin).json()["counts"] == {"cancelled": 2, "skipped": 1}


def test_stop(client, admin, world, monkeypatch):
    setup(client, admin, world, ["student"])
    assert client.post(URL, headers=admin, json=dict(revision=1, recipients=[], delay=10)).status_code == 200
    assert not absence.process_one()
    assert client.get(URL + "/history", headers=admin).json()["counts"] == {"cancelled": 1}


def test_failure(client, admin, world, monkeypatch):
    setup(client, admin, world, ["student", "warden"])

    assert client.get(URL + "/history", headers=admin).json()["counts"] == {"queued": 2}

    def failed(address, *args):
        if address == "wa@test.edu":
            raise TimeoutError()
        raise absence.notify.Rejected()

    monkeypatch.setattr(absence.notify, "deliver", failed)
    for minutes in [0, 6, 17]:
        monkeypatch.setattr(absence, "now", lambda minutes=minutes: now() + timedelta(minutes=minutes))
        absence.sweep()
    history = client.get(URL + "/history", headers=admin).json()
    assert history["counts"] == {"unknown": 1, "rejected": 1}, history
    assert {i["state"]: i["attempts"] for i in history["items"]} == {"unknown": 1, "rejected": 3}


def test_revoked_contacts_and_scope(client, admin, world, monkeypatch):
    sid = world["student"]["id"]
    guardian = URL + "/guardian/" + sid
    details = dict(email="family@test.edu", revision=0, authorized=True)
    assert client.post(guardian, headers=admin, json=details).status_code == 200
    assert client.post(guardian, headers=admin, json=details).status_code == 409
    setup(client, admin, world, ["guardian", "warden"])
    assert (
        client.patch(
            "/api/v1/students/" + sid, headers=admin, json={"parent_name": "Changed contact"}
        ).status_code
        == 200
    )
    assert client.get(guardian, headers=admin).json() == {"email": None, "revision": 2}
    staff = client.get("/api/v1/staff", headers=admin).json()
    wa = next(u for u in staff if u["email"] == "wa@test.edu")
    assert (
        client.patch(
            "/api/v1/staff/" + wa["id"],
            headers=admin,
            json={"hostel_ids": [], "access_revision": wa["access_revision"]},
        ).status_code
        == 200
    )
    sent = []
    monkeypatch.setattr(absence.notify, "deliver", lambda *args: sent.append(args))
    absence.sweep()
    assert not sent
    assert client.get(URL + "/history", headers=admin).json()["counts"] == {"cancelled": 2}


def test_provider_response(monkeypatch):
    from unittest.mock import patch

    import pytest

    monkeypatch.setattr(absence.settings, "mail_provider", "brevo")
    monkeypatch.setattr(absence.settings, "dev_mode", False)
    with patch("app.notify.http.client.HTTPSConnection") as transport:
        for status in [201, 400, 503]:
            transport.return_value.getresponse.return_value.status = status
            if status == 201:
                absence.notify.deliver("one@test.edu", "subject", "content")
            else:
                with pytest.raises(OSError) as failure:
                    absence.notify.deliver("one@test.edu", "subject", "content")
                assert isinstance(failure.value, absence.notify.Rejected) == (status == 400)
