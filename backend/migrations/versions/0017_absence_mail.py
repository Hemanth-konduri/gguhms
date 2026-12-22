"""Configurable absence mail, guardian permissions and durable queue."""

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    for table in ("absence_mail", "absence_guardians", "absence_policies"):
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS(SELECT FROM public.{table})")):
            raise RuntimeError("Absence mail data exists. Use a reviewed backup.")
        op.drop_table(table)
