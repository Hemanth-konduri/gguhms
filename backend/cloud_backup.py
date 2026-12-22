"""Encrypted application data snapshots for revisions 0013 through 0020."""

import getpass
import hashlib
import io
import json
import os
import secrets
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg import sql
from sqlalchemy.engine import make_url

from app import models

ROOT = Path(__file__).resolve().parent
HOST = "aws-1-ap-south-1.pooler.supabase.com"
EXPECTED_USER_DIGEST = "b1960e115c81d8fa0177621f36b825de8c4dd24e2ea43624db4f258381dabc78"
TABLES = [t.name for t in models.Base.metadata.sorted_tables] + ["alembic_version"]
MAGIC = b"GGU-0013-v1"


def snapshot_tables(revision):
    v18 = [
        name
        for name in TABLES
        if name not in {"leave_events", "leave_requests", "outing_change_requests", "outing_windows"}
    ]
    v17 = [name for name in v18 if name not in {"attendance_corrections", "push_targets", "push_jobs"}]
    v16 = [name for name in v17 if not name.startswith("absence_")]
    previous = [name for name in v16 if name != "attendance_records"]
    if revision == "0013":
        return [name for name in previous if name not in {"roll_calls", "roll_members", "attendance_proofs"}]
    if revision == "0014":
        return [name for name in previous if name != "attendance_proofs"]
    if revision == "0015":
        return previous
    if revision == "0016":
        return v16
    if revision == "0017":
        return v17
    if revision == "0018":
        return v18
    if revision in ("0019", "0020"):
        return TABLES
    raise ValueError("Unexpected schema")


def key(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=256 * 1024**2, dklen=32)


def cloud_connection(raw):
    url = make_url(raw)
    if (
        url.host,
        url.port,
        url.database,
        hashlib.sha256((url.username or "").encode()).hexdigest(),
        url.drivername,
    ) != (
        HOST,
        5432,
        "postgres",
        EXPECTED_USER_DIGEST,
        "postgresql+psycopg",
    ) or not url.password:
        raise ValueError("Unexpected database")
    os.chdir(ROOT)
    if (
        hashlib.sha256(Path("supabase.crt").read_bytes()).hexdigest()
        != "1dcaafbf6fda7f21e34ff35825c1a1354408ea11e5839157e690af851c73453a"
    ):
        raise ValueError("Check certificate")
    return psycopg.connect(
        host=HOST,
        port=5432,
        dbname="postgres",
        user=url.username,
        password=url.password,
        sslmode="verify-full",
        sslrootcert="supabase.crt",
        connect_timeout=15,
        client_encoding="UTF8",
    )


def export(conn, password, path):
    if len(password.strip()) < 16:
        raise ValueError("Use a strong backup passphrase")
    buf = io.BytesIO()
    metadata = {"created": datetime.now(timezone.utc).isoformat(), "columns": {}}
    counts = {}
    with conn.transaction(), conn.cursor() as cur, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cur.execute("SET LOCAL statement_timeout='90s'")
        cur.execute("SET LOCAL DateStyle='ISO, YMD'")
        cur.execute("SET LOCAL TimeZone='UTC'")
        cur.execute("SELECT version_num FROM public.alembic_version")
        [(revision,)] = cur.fetchall()
        tables = snapshot_tables(revision)
        cur.execute("""SELECT tablename FROM pg_tables WHERE schemaname='public'
            AND tablename<>'spatial_ref_sys'""")
        if {r[0] for r in cur} != set(tables):
            raise ValueError("Unexpected table set")
        cur.execute("""SELECT tablename FROM pg_policies WHERE schemaname='public'
            AND roles=ARRAY['hostel_runtime']::name[] AND cmd='ALL' AND qual='true'
            AND permissive='PERMISSIVE' AND pg_has_role(current_user,'hostel_runtime','USAGE')
            AND NOT EXISTS(SELECT FROM pg_policies p WHERE p.schemaname='public' AND p.permissive='RESTRICTIVE')""")
        if {r[0] for r in cur} != set(tables):
            raise ValueError("Incomplete access")
        for table in tables:
            ident = sql.Identifier("public", table)
            cur.execute(sql.SQL("SELECT * FROM {} LIMIT 0").format(ident))
            metadata["columns"][table] = [c.name for c in cur.description]
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(ident))
            counts[table] = cur.fetchone()[0]
            with (
                cur.copy(sql.SQL("COPY (SELECT * FROM {}) TO STDOUT").format(ident)) as source,
                archive.open(table, "w") as dest,
            ):
                for data in source:
                    dest.write(data)
        archive.writestr("counts.json", json.dumps(counts))
        archive.writestr("snapshot.json", json.dumps(metadata))
        bootstrap = (ROOT / "supabase-bootstrap.sql").read_bytes()
        if revision >= "0014":
            bootstrap += b"\nBEGIN;\n" + (ROOT / "migrations/versions/0014_roll_calls.sql").read_bytes()
            bootstrap += b"\nUPDATE public.alembic_version SET version_num='0014';\nCOMMIT;\n"
        if revision >= "0015":
            bootstrap += (
                b"\nBEGIN;\n" + (ROOT / "migrations/versions/0015_attendance_proofs.sql").read_bytes()
            )
            bootstrap += b"\nUPDATE public.alembic_version SET version_num='0015';\nCOMMIT;\n"
        if revision >= "0016":
            bootstrap += (
                b"\nBEGIN;\n" + (ROOT / "migrations/versions/0016_attendance_records.sql").read_bytes()
            )
            bootstrap += b"\nUPDATE public.alembic_version SET version_num='0016';\nCOMMIT;\n"
        if revision >= "0017":
            bootstrap += b"\nBEGIN;\n" + (ROOT / "migrations/versions/0017_absence_mail.sql").read_bytes()
            bootstrap += b"\nUPDATE public.alembic_version SET version_num='0017';\nCOMMIT;\n"
        if revision >= "0018":
            bootstrap += b"\nBEGIN;\n" + (ROOT / "migrations/versions/0018_student_calendar.sql").read_bytes()
            bootstrap += b"\nUPDATE public.alembic_version SET version_num='0018';\nCOMMIT;\n"
        for version in ("0019", "0020"):
            if revision >= version:
                [migration] = (ROOT / "migrations/versions").glob(version + "_*.sql")
                bootstrap += b"\nBEGIN;\n" + migration.read_bytes()
                bootstrap += (
                    f"\nUPDATE public.alembic_version SET version_num='{version}';\nCOMMIT;\n".encode()
                )
        if revision >= "0019":
            bootstrap += b"\n" + (ROOT / "runtime-grants.sql").read_bytes()
        archive.writestr("supabase-bootstrap.sql", bootstrap)
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    encrypted = AESGCM(key(password, salt)).encrypt(nonce, buf.getvalue(), MAGIC)
    # Only publish authenticated, complete snapshots. Hard linking never replaces an older file.
    with tempfile.TemporaryDirectory(dir=path.parent) as stage:
        candidate = Path(stage) / "encrypted.tmp"
        with candidate.open("xb") as output:
            output.write(MAGIC + salt + nonce + encrypted)
            output.flush()
            os.fsync(output.fileno())
        with read_backup(candidate, password) as checked:
            if json.loads(checked.read("counts.json")) != counts:
                raise ValueError("Count verification failed")
        os.link(candidate, path)


def read_backup(path, password):
    content = path.read_bytes()
    if not content.startswith(MAGIC):
        raise ValueError("Unknown backup")
    data = content[len(MAGIC) :]
    plain = AESGCM(key(password, data[:16])).decrypt(data[16:28], data[28:], MAGIC)
    archive = zipfile.ZipFile(io.BytesIO(plain))
    tables = snapshot_tables(archive.read("alembic_version").decode().strip())
    names = set(archive.namelist())
    expected = set(tables) | {"counts.json", "supabase-bootstrap.sql"}
    if len(names) != len(archive.namelist()) or archive.testzip() or names - {"snapshot.json"} != expected:
        raise ValueError("Incomplete archive")
    if "snapshot.json" in names:
        meta = json.loads(archive.read("snapshot.json"))
        if set(meta["columns"]) != set(tables) or not datetime.fromisoformat(meta["created"]).tzinfo:
            raise ValueError("Incomplete metadata")
    counts = json.loads(archive.read("counts.json"))
    if set(counts) != set(tables):
        raise ValueError("Incomplete counts")
    for name in tables:
        if archive.read(name).count(b"\n") != counts[name]:
            raise ValueError("Incomplete table")
    return archive


def restore_local(conn, path, password):
    """Restore into an empty isolated drill database at the same revision."""
    if (
        conn.info.host != "127.0.0.1"
        or conn.info.hostaddr != "127.0.0.1"
        or conn.info.dbname != "restore_test"
    ):
        raise ValueError("Requires disposable local restore_test")
    with read_backup(path, password) as archive, conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT version_num FROM public.alembic_version")
        revision = archive.read("alembic_version").decode().strip()
        if cur.fetchall() != [(revision,)]:
            raise ValueError("Unexpected schema")
        counts = json.loads(archive.read("counts.json"))
        columns = (
            json.loads(archive.read("snapshot.json"))["columns"]
            if "snapshot.json" in archive.namelist()
            else None
        )
        cur.execute("SET LOCAL lock_timeout='5s'")
        cur.execute("SET LOCAL DateStyle='ISO, YMD'")
        cur.execute("SET LOCAL TimeZone='UTC'")
        cur.execute("ALTER TABLE public.bed_allocations DISABLE TRIGGER record_placement")
        for name in snapshot_tables(revision):
            if name == "alembic_version":
                continue
            table = sql.Identifier("public", name)
            cur.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(table))
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(table))
            if cur.fetchone()[0]:
                raise ValueError("Target must be empty")
            target = table
            if columns:
                cur.execute(sql.SQL("SELECT * FROM {} LIMIT 0").format(table))
                if sorted(c.name for c in cur.description) != sorted(columns[name]):
                    raise ValueError("Different target columns")
                target = sql.SQL("{} ({})").format(
                    table, sql.SQL(",").join(map(sql.Identifier, columns[name]))
                )
            with cur.copy(sql.SQL("COPY {} FROM STDIN").format(target)) as dest:
                dest.write(archive.read(name))
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(table))
            if cur.fetchone()[0] != counts[name]:
                raise ValueError("Restored counts differ")
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cur.execute("ALTER TABLE public.bed_allocations ENABLE TRIGGER record_placement")
        for name in ("audit_log", "placement_events", "face_consents", "leave_events"):
            if name not in counts:
                continue
            cur.execute(
                sql.SQL("SELECT setval(%s,coalesce(max(id),1),max(id) IS NOT NULL) FROM {}").format(
                    sql.Identifier("public", name)
                ),
                ("public." + name + "_id_seq",),
            )


def main():
    if not sys.stdin.isatty():
        raise SystemExit("Use an interactive terminal.")
    if len(sys.argv) == 3 and sys.argv[1] == "--restore-local":
        password = getpass.getpass("Backup passphrase: ")
        port = int(input("Isolated local PostgreSQL port: "))
        user = input("Local restore_test owner: ").strip()
        if not user:
            raise ValueError("Missing owner")
        with psycopg.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=port,
            dbname="restore_test",
            user=user,
            password=getpass.getpass("Local owner password: "),
            connect_timeout=10,
        ) as conn:
            restore_local(conn, Path(sys.argv[2]), password)
        print("Restored and checked local restore_test. Keep it isolated.")
        return
    if len(sys.argv) == 2:
        with read_backup(Path(sys.argv[1]), getpass.getpass("Backup passphrase: ")):
            print("Verified encrypted snapshot.")
        return
    if len(sys.argv) != 1:
        raise ValueError("Unexpected options")
    password = getpass.getpass("Choose a new backup passphrase (16+ characters): ")
    if len(password) < 16 or password != getpass.getpass("Repeat passphrase: "):
        raise SystemExit("Passphrases differ or are too short.")
    raw = os.environ.get("DATABASE_URL", "")
    if not raw:
        input("Copy DATABASE_URL from Render now, then press Enter here without pasting. ")
        raw = subprocess.check_output(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "$s=Get-Clipboard -Raw; Set-Clipboard -Value Cleared; [Console]::Write($s.Trim())",
            ],
            text=True,
        ).strip()
    folder = Path(os.environ["LOCALAPPDATA"]) / "GGU Hostels" / "Backups"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / datetime.now(timezone.utc).strftime("cloud-%Y%m%d-%H%M%S.ggu")
    with cloud_connection(raw) as conn:
        export(conn, password, path)
    print("Verified encrypted snapshot.", path)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(
            f"Backup failed ({type(exc).__name__}). No cloud changes made. Check connection, certificate and passphrase."
        )
