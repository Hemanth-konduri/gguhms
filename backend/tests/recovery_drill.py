"""Opt-in cross-schema drill from the Supabase bootstrap into a clean Alembic database."""

import secrets

import psycopg
import pytest
from cryptography.exceptions import InvalidTag

import backup_job
from cloud_backup import read_backup, restore_local

from .conftest import url
from .test_attendance import open_for_student


def connect(name):
    return psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=url.port,
        user=url.username,
        password=url.password,
        dbname=name,
        autocommit=True,
    )


def test_recovery(client, admin, world, tmp_path, monkeypatch):
    assert url.host == "127.0.0.1" and url.port
    call = open_for_student(client, admin, world)
    path = f"/api/v1/attendance/{call}/"
    room = client.get(path + "rooms", headers=world["wa"]).json()["rooms"][0]
    result = client.post(
        path + "manual",
        headers=world["wa"],
        json={
            "room_id": room["id"],
            "targets": [{"student_id": world["student"]["id"], "revision": 0}],
            "status": "present",
            "checked_in_person": True,
        },
    )
    assert result.status_code == 200, result.text

    def restricted(_):
        db = connect("hostel_test")
        db.execute("SET ROLE hostel_runtime")
        return db

    monkeypatch.setattr(backup_job, "cloud_connection", restricted)
    password = secrets.token_urlsafe(36)
    file = backup_job.run(tmp_path, "synthetic", password)
    assert backup_job.run(tmp_path, "", password, check=True) == file
    with pytest.raises(InvalidTag):
        read_backup(file, "incorrect")
    corrupt = tmp_path / "broken.ggu"
    corrupt.write_bytes(file.read_bytes()[:-1])
    with pytest.raises(InvalidTag):
        read_backup(corrupt, password)
    with connect("hostel_test") as source:
        with pytest.raises(ValueError, match="disposable"):
            restore_local(source, file, password)
        audit_id = source.execute("SELECT max(id) FROM audit_log").fetchone()[0]
    with connect("restore_test") as db:
        restore_local(db, file, password)
        assert db.execute("SELECT student_id::text,status FROM attendance_records").fetchall() == [
            (world["student"]["id"], "present")
        ]
        assert db.execute("SELECT nextval('audit_log_id_seq')").fetchone()[0] == audit_id + 1
        assert (
            db.execute("SELECT tgenabled FROM pg_trigger WHERE tgname='record_placement'").fetchone()[0]
            == "O"
        )
        with pytest.raises(ValueError, match="empty"):
            restore_local(db, file, password)
        assert db.execute("SELECT count(*) FROM attendance_records").fetchone()[0] == 1
