"""Windows scheduled backup entry point. Never accepts secrets on the command line."""

import base64
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cloud_backup import cloud_connection, export, read_backup


def run(folder, raw, password, *, check=False):
    folder = folder.resolve()
    if check:
        latest = max(folder.glob("daily-????????-??????-??????.ggu"), default=None)
        if latest is None:
            raise ValueError("No scheduled backup")
        with read_backup(latest, password) as archive:
            created = datetime.fromisoformat(json.loads(archive.read("snapshot.json"))["created"])
            if not timedelta() <= datetime.now(timezone.utc) - created <= timedelta(hours=26):
                raise ValueError("Stale backup or clock error")
        return latest
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / datetime.now(timezone.utc).strftime("daily-%Y%m%d-%H%M%S-%f.ggu")
    with cloud_connection(raw) as conn:
        export(conn, password, path)
    return path


def main():
    if sys.argv[1:] not in (["run"], ["check"]) or sys.stdin.isatty():
        raise ValueError("Use scheduled-backup.ps1")
    raw, password = (
        base64.b64decode(sys.stdin.buffer.readline().strip(), validate=True).decode() for _ in range(2)
    )
    folder = Path(os.environ["LOCALAPPDATA"]) / "GGU Hostels" / "Backups"
    path = run(folder, raw, password, check=sys.argv[1] == "check")
    print("Verified", path.name)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Backup check failed ({type(exc).__name__}). Check the recovery guide.")
