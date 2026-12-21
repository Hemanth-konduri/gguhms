"""Local owner utility. Back up first and stop API writes before upgrading."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from upgrade_rooms import local_url


def main():
    url = local_url()
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    cfg = Config("alembic.ini")
    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as conn:
        if conn.scalar(text("SELECT version_num FROM alembic_version")) not in ("0011", "0012", "0013"):
            raise SystemExit("Complete Phase 2B first.")
    command.upgrade(cfg, "0013")
    command.check(cfg)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(Path("runtime-grants.sql").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
