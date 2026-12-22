"""Offline job checks with a synthetic encrypted, empty revision 0020 archive."""

import io
import json
import os
import secrets
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import backup_job
import cloud_backup as backup


def snapshot(folder, password, hours=0, legacy=False):
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc) - timedelta(hours=hours)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for table in backup.TABLES:
            archive.writestr(table, "0020\n" if table == "alembic_version" else "")
        archive.writestr("supabase-bootstrap.sql", "-- synthetic")
        archive.writestr("counts.json", json.dumps({t: int(t == "alembic_version") for t in backup.TABLES}))
        if not legacy:
            archive.writestr(
                "snapshot.json",
                json.dumps({"created": stamp.isoformat(), "columns": dict.fromkeys(backup.TABLES, [])}),
            )
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    path = folder / "daily-20300101-020000-000001.ggu"
    path.write_bytes(
        backup.MAGIC
        + salt
        + nonce
        + AESGCM(backup.key(password, salt)).encrypt(nonce, data.getvalue(), backup.MAGIC)
    )
    return path


def test_health_uses_encrypted_time_and_fails_closed(tmp_path):
    with pytest.raises(ValueError, match="No scheduled"):
        backup_job.run(tmp_path, "", "synthetic", check=True)
    snapshot(tmp_path, "synthetic", hours=27)
    with pytest.raises(ValueError, match="Stale"):
        backup_job.run(tmp_path, "", "synthetic", check=True)
    with backup.read_backup(snapshot(tmp_path, "synthetic", legacy=True), "synthetic") as archive:
        assert "snapshot.json" not in archive.namelist()


def test_wrong_connection_and_remote_restore_blocked(tmp_path):
    from types import SimpleNamespace

    with pytest.raises(ValueError, match="Unexpected database"):
        backup_job.run(tmp_path, "postgresql+psycopg://user:example@localhost/test", "synthetic")
    info = SimpleNamespace(host="127.0.0.1", hostaddr="192.0.2.1", dbname="restore_test")
    with pytest.raises(ValueError, match="disposable"):
        backup.restore_local(SimpleNamespace(info=info), tmp_path / "absent.ggu", "synthetic")
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI only")
def test_windows_private_pipe_and_dpapi(tmp_path):
    root = tmp_path / "GGU Hostels"
    password = secrets.token_urlsafe(24)
    snapshot(root / "Backups", password)
    script = Path(backup.__file__).with_name("scheduled-backup.ps1")
    # Run Check only. Use a disposable profile path with no schedule, clipboard or network.
    proc = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            r"""
        $ErrorActionPreference = 'Stop'
        $value = ConvertTo-SecureString ([Console]::ReadLine()) -AsPlainText -Force
        [PSCustomObject]@{Url=$value; Passphrase=$value} | Export-Clixml -LiteralPath (Join-Path $env:LOCALAPPDATA 'GGU Hostels\daily-backup.xml')
        & $env:GGU_TEST_SCRIPT -Mode Check
    """,
        ],
        env={
            **{k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"},
            "LOCALAPPDATA": str(tmp_path),
            "GGU_TEST_SCRIPT": str(script),
        },
        input=password + "\n",
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert password not in proc.stdout + proc.stderr
    assert proc.returncode == 0 and "Verified daily-" in proc.stdout, proc.stderr
    assert password not in (root / "daily-backup.xml").read_text(encoding="utf-16")
