from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import coverage_policy
from app.db import SessionLocal

from .conftest import Phone, student_login
from .test_staff_scope import API, HOSTELS, STAFF, STUDENTS, login
from .test_staff_scope import blocks as blocks

URL = API + "/coverage"


@pytest.fixture
def plan(client, admin, world, blocks, monkeypatch):
    names = {u["email"]: u["id"] for u in client.get(STAFF, headers=admin).json()}
    clock = [datetime.now(timezone.utc)]
    monkeypatch.setattr(coverage_policy, "now", lambda: clock[0])
    return clock, dict(
        warden_id=names["wb@test.edu"],
        regular_id=names["wa@test.edu"],
        hostel_id=world["a"]["id"],
        block_id=blocks["A"],
        reason="Weekend rotation",
        ends_at=(clock[0] + timedelta(hours=2)).isoformat(),
    )


def test_window(client, admin, world, plan):
    clock, p = plan
    start = clock[0] + timedelta(hours=1)
    p["starts_at"] = start.isoformat()
    assert client.post(URL, headers=admin, json=p).status_code == 201
    wb = world["wb"]

    def check(state, total):
        assert client.get(URL + "?status=" + state, headers=admin).json()["total"] == 1
        assert client.get(STUDENTS, headers=wb).json()["total"] == total
        assert client.get(STUDENTS, headers=world["wa"]).json()["total"] == 1
        profile = client.get(API + "/auth/me", headers=wb).json()
        assert len(profile["temporary_coverage"]) == total
        assert profile["hostel_ids"] == [world["b"]["id"]]
        assert len(client.get(HOSTELS, headers=wb).json()) == 1 + total

    check("scheduled", 0)
    clock[0] = start
    check("active", 1)
    h = HOSTELS + "/" + p["hostel_id"]
    assert [b["code"] for b in client.get(h + "/blocks", headers=wb).json()] == ["A"]
    assert client.get(API + "/survey/report?hostel_id=" + p["hostel_id"], headers=wb).status_code == 403
    clock[0] = datetime.fromisoformat(p["ends_at"])
    check("expired", 0)


def test_cancel_and_roles(client, admin, world, plan):
    _, p = plan
    p["block_id"] = None
    cid = client.post(URL, headers=admin, json=p).json()["id"]
    cancel = URL + "/" + cid + "/cancel"
    assert client.get(STUDENTS, headers=world["wb"]).json()["total"] == 1
    token = student_login(client, "21CS001", Phone("coverage-test")).json()["access_token"]
    chief = login(client, admin, "chief", "chief_warden", categories=["boys"])
    for headers in [{}, chief, world["wb"], world["wa"], {"Authorization": "Bearer " + token}]:
        for r in (
            client.get(URL, headers=headers),
            client.post(URL, headers=headers, json=p),
            client.post(cancel, headers=headers, json={"reason": "Return"}),
        ):
            assert r.status_code in (401, 403)
    assert client.post(cancel, headers=admin, json={"reason": " "}).status_code == 422
    for status in [200, 409]:
        assert client.post(cancel, headers=admin, json={"reason": "Return"}).status_code == status
    assert client.get(STUDENTS, headers=world["wb"]).json()["total"] == 0
    assert (
        client.get(URL + "?status=cancelled", headers=admin).json()["items"][0]["cancel_reason"] == "Return"
    )
    with SessionLocal() as db:
        assert not db.scalar(text("select has_table_privilege('warden_coverage','UPDATE,DELETE')"))
        assert sorted(db.scalars(text("select action from audit_log where action like 'coverage.%'"))) == [
            "coverage.cancelled",
            "coverage.created",
        ]


def test_conflicts(client, admin, plan, world):
    clock, p = plan

    def create(**extra):
        return client.post(URL, headers=admin, json=p | extra).status_code

    for invalid in [
        dict(ends_at="2035-01-01T12:00"),
        dict(ends_at=clock[0].isoformat()),
        dict(regular_id=p["warden_id"]),
        dict(warden_id=world["student"]["id"]),
        dict(reason=" "),
        dict(hostel_id=world["b"]["id"]),
        dict(status="active"),
    ]:
        assert create(**invalid) in (400, 422)
    assert (
        client.post(URL, headers=admin, json={k: v for k, v in p.items() if k != "block_id"}).status_code
        == 422
    )
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: create(), range(2))) == [201, 409]
    assert create(block_id=None) == 409
    assert create(starts_at=p["ends_at"], ends_at=(clock[0] + timedelta(hours=3)).isoformat()) == 201
    assert create(warden_id=p["regular_id"], regular_id=None) == 409


@pytest.mark.parametrize("change", ["regular_id", "warden_id", "category"])
def test_no_revival(client, admin, plan, world, change):
    clock, p = plan
    if change == "category":
        p.update(
            hostel_id=world["b"]["id"], warden_id=p["regular_id"], regular_id=p["warden_id"], block_id=None
        )
    p["starts_at"] = (clock[0] + timedelta(minutes=1)).isoformat()
    assert client.post(URL, headers=admin, json=p).status_code == 201
    if change == "category":
        for category in ("boys", "girls"):
            assert (
                client.patch(
                    HOSTELS + "/" + p["hostel_id"], headers=admin, json={"category": category}
                ).status_code
                == 200
            )
    else:
        for status in ("disabled", "active"):
            assert (
                client.patch(STAFF + "/" + p[change], headers=admin, json={"status": status}).status_code
                == 200
            )
    clock[0] += timedelta(hours=1)
    assert client.get(URL + "?status=cancelled", headers=admin).json()["total"] == 1
    assert client.get(URL + "?status=active", headers=admin).json()["total"] == 0


def test_temporary_fills_gap(client, admin, plan, blocks):
    _, p = plan
    uid = p.pop("regular_id")
    assert (
        client.patch(
            STAFF + "/" + uid, headers=admin, json={"hostel_ids": [], "access_revision": 1}
        ).status_code
        == 200
    )
    url = API + "/administration/overview"
    assert len(client.get(url, headers=admin).json()["unassigned"]) == 2
    assert client.post(URL, headers=admin, json=p).status_code == 201
    assert client.get(url, headers=admin).json()["unassigned"] == ["BH1 / B"]
    assert client.post(URL, headers=admin, json=p | {"block_id": blocks["B"]}).status_code == 201
    assert client.get(url, headers=admin).json()["unassigned"] == []
    path = HOSTELS + "/" + p["hostel_id"] + "/blocks/" + blocks["B"]
    assert client.patch(path, headers=admin, json={"active": False, "revision": 1}).status_code == 200
    assert client.get(URL + "?status=cancelled", headers=admin).json()["total"] == 1


def test_expiry_during_write_rolls_back(client, admin, plan, world, monkeypatch):
    from app.routers import students

    clock, p = plan
    assert client.post(URL, headers=admin, json=p).status_code == 201
    path = STUDENTS + "/" + world["student"]["id"]
    wb = world["wb"]
    assert client.patch(path, headers=wb, json={"block": "B"}).status_code == 403
    assert client.patch(path, headers=wb, json={"name": "Allowed"}).status_code == 200
    record = students.audit

    def expire_before_commit(*args, **kwargs):
        record(*args, **kwargs)
        clock[0] = datetime.fromisoformat(p["ends_at"])

    monkeypatch.setattr(students, "audit", expire_before_commit)
    result = client.patch(path, headers=wb, json={"name": "Too late"})
    assert result.status_code == 409
    assert "COVERAGE_CHANGED" in result.text
    assert client.get(path, headers=admin).json()["name"] == "Allowed"
    assert client.get(path, headers=wb).status_code == 403


def test_production_refuses_mutable_history(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    from .conftest import cleanup_engine

    monkeypatch.setattr(main.settings, "environment", "production")
    with TestClient(main.app):
        pass
    # Connect as the disposable test owner, with an uncommitted grant change.
    # Roll back even on a failed assertion. Never modify the configured application DB.
    from contextlib import nullcontext
    from types import SimpleNamespace

    with cleanup_engine.connect() as owner:
        owner.execute(text("GRANT UPDATE (reason) ON coverage_cancellations TO hostel_runtime"))
        owner.execute(text("SET LOCAL ROLE hostel_runtime"))
        monkeypatch.setattr(main, "engine", SimpleNamespace(connect=lambda: nullcontext(owner)))
        with pytest.raises(RuntimeError, match="restricted application"):
            with TestClient(main.app):
                pass
