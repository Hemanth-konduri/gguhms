"""Apply housing and location migrations to a local development database."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def local_url():
    raw = os.getenv("DATABASE_URL", "")
    # Never redirect an explicit test or operator-supplied URL to the local owner.
    if os.getenv("APP_ENV") != "test" and os.getenv("MIGRATION_DATABASE_URL"):
        raw = os.environ["MIGRATION_DATABASE_URL"]
    for filename in (".env.migrations", ".env"):
        path = Path(__file__).with_name(filename)
        if raw or not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            if key.strip() in {"DATABASE_URL", "MIGRATION_DATABASE_URL"}:
                raw = value.strip().strip("'").strip('"')
                break
    if not raw:
        raise SystemExit("Set DATABASE_URL in backend/.env or run from your configured API terminal.")
    try:
        url = make_url(raw)
        if (
            url.drivername != "postgresql+psycopg"
            or url.host not in {"127.0.0.1", "localhost"}
            or url.query
            or url.database not in {"hostel_attendance", "hostel_test"}
        ):
            raise ValueError
    except Exception:
        raise SystemExit(
            "Expected a local postgresql+psycopg URL for hostel_attendance or hostel_test."
        ) from None
    return url


def main():
    url = local_url()
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    os.chdir(Path(__file__).resolve().parent)
    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as db:
        versions = list(db.scalars(text("SELECT version_num FROM alembic_version")))
        if versions not in (
            ["0003"],
            ["0004"],
            ["0005"],
            ["0006"],
            ["0007"],
            ["0008"],
            ["0009"],
            ["0010"],
            ["0011"],
        ):
            raise SystemExit("Expected revision 0003 through 0011. No changes made.")
        print("Local database", url.database, "at revision", versions[0])
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "0011")
    with engine.begin() as db:
        if db.scalar(text("SELECT to_regrole('hostel_runtime') IS NOT NULL")) and db.scalar(
            text("SELECT has_table_privilege('hostel_runtime','students','INSERT')")
        ):
            db.execute(text("GRANT SELECT, INSERT ON block_location_rules TO hostel_runtime"))
            db.execute(text("GRANT SELECT ON placement_events TO hostel_runtime"))
            db.execute(text("GRANT SELECT, INSERT, UPDATE ON rooms TO hostel_runtime"))
            db.execute(
                text("GRANT SELECT, INSERT ON warden_coverage, coverage_cancellations TO hostel_runtime")
            )
            db.execute(
                text("GRANT SELECT, INSERT, DELETE ON chief_categories, warden_blocks TO hostel_runtime")
            )
            db.execute(
                text("GRANT SELECT, INSERT, UPDATE (name, active, revision) ON floors TO hostel_runtime")
            )
            db.execute(
                text("GRANT SELECT, INSERT, UPDATE (name, active, revision) ON blocks TO hostel_runtime")
            )
            db.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON bed_allocations TO hostel_runtime"))
            db.execute(text("GRANT SELECT, INSERT ON location_rules TO hostel_runtime"))
            db.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON location_challenges TO hostel_runtime"))
            db.execute(text("GRANT SELECT(version_num) ON alembic_version TO hostel_runtime"))
        db.execute(text("SELECT category FROM hostels LIMIT 0"))
        db.execute(text("SELECT code FROM blocks LIMIT 0"))
        db.execute(text("SELECT level FROM floors LIMIT 0"))
        db.execute(text("SELECT access_revision FROM users LIMIT 0"))
        db.execute(text("SELECT assignment_id FROM placement_events LIMIT 0"))
        db.execute(text("SELECT block_id FROM block_location_rules LIMIT 0"))
        db.execute(text("SELECT ends_at FROM warden_coverage LIMIT 0"))
        db.execute(text("SELECT coverage_id FROM coverage_cancellations LIMIT 0"))
        db.execute(text("SELECT category FROM chief_categories LIMIT 0"))
        db.execute(text("SELECT block_id FROM warden_blocks LIMIT 0"))
        db.execute(text("SELECT version FROM location_rules LIMIT 0"))
        db.execute(text("SELECT nonce FROM location_challenges LIMIT 0"))
        db.execute(text("SELECT id FROM rooms LIMIT 0"))
        db.execute(text("SELECT student_id FROM bed_allocations LIMIT 0"))
    # This helper deliberately targets the last housing revision. Compare its
    # schema without requiring the optional Phase 3 consent migration.
    from app.models import Base

    def include_housing(obj, name, kind, reflected, other):
        return kind != "table" or name not in {"spatial_ref_sys", "face_consents", "face_templates", "face_challenges", "identity_reviews", "alembic_version"}

    with engine.connect() as db:
        context = MigrationContext.configure(db, opts={"include_object": include_housing})
        if compare_metadata(context, Base.metadata):
            raise RuntimeError("Housing schema differs from the expected revision 0011.")
    print("Housing, location and staff access verified at revision 0011.")


if __name__ == "__main__":
    main()
