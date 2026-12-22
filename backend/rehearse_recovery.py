"""Rehearse the hosted SQL to Alembic restore on a private, temporary Windows PostgreSQL cluster."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def rehearse(bin_dir, folder):
    password = secrets.token_hex(32)
    # Do not inherit connection overrides, service files or production application settings.
    env = {
        k: v for k, v in os.environ.items() if not k.upper().startswith(("PG", "DATABASE_", "TEST_DATABASE_"))
    }
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    env.update(
        PGHOST="127.0.0.1",
        PGPORT=port,
        PGUSER="review",
        PGPASSWORD=password,
        APP_ENV="test",
        JWT_SECRET=secrets.token_hex(48),
        OTP_SECRET=secrets.token_hex(48),
    )
    base = f"postgresql+psycopg://review:{password}@127.0.0.1:{port}/"

    def run(*args):
        subprocess.run(args, cwd=ROOT, env=env, check=True)

    def pg(name, *args):
        run(bin_dir / (name + ".exe"), *args)

    def sql(*args):
        pg("psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", "hostel_test", *args)

    pw_file = folder / "password"
    pw_file.write_text(password, encoding="ascii")
    data = folder / "cluster"
    pg(
        "initdb",
        "-D",
        data,
        "-U",
        "review",
        "--auth=scram-sha-256",
        "--pwfile",
        pw_file,
        "-E",
        "UTF8",
        "--locale=C",
    )
    pg("pg_ctl", "-D", data, "-l", folder / "server.log", "-o", f"-p {port} -h 127.0.0.1", "-w", "start")
    try:
        pg("createdb", "restore_test")
        pg("createdb", "hostel_test")
        env["DATABASE_URL"] = base + "restore_test"
        run(sys.executable, "-m", "alembic", "upgrade", "head")
        env["TEST_DATABASE_URL"] = env["DATABASE_URL"] = base + "hostel_test"
        sql(
            "-c",
            "CREATE SCHEMA extensions; CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role; ALTER DATABASE hostel_test SET search_path TO public,extensions",
        )
        setup = (ROOT / "supabase-bootstrap.sql").read_text(encoding="utf-8")
        if not (bin_dir.parent / "share" / "extension" / "postgis.control").exists():
            print("PostGIS unavailable. Skipping only extension creation for this local drill.", flush=True)
            setup = setup.replace("CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;", "")
        source = folder / "bootstrap.sql"
        source.write_text(setup, encoding="utf-8")
        sql("-f", source)
        for revision in ("0014", "0015", "0016", "0017", "0018", "0019", "0020"):
            [migration] = (ROOT / "migrations/versions").glob(revision + "_*.sql")
            sql(
                "-f",
                migration.relative_to(ROOT),
                "-c",
                f"UPDATE public.alembic_version SET version_num='{revision}'",
            )
        sql("-f", "runtime-grants.sql")
        run(
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/recovery_drill.py",
            "--tb=short",
            "--basetemp",
            folder / "pytest",
        )
    finally:
        pg("pg_ctl", "-D", data, "-w", "stop")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ggu-drill-") as directory:
        rehearse(
            Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Program Files\PostgreSQL\18\bin").resolve(),
            Path(directory),
        )
