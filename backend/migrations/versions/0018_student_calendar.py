"""Student corrections and opt-in reminders."""

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    for table in ("push_jobs", "push_targets", "attendance_corrections"):
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS(SELECT FROM public.{table})")):
            raise RuntimeError(
                "Student history or notification subscriptions exist. Restore a reviewed backup."
            )
        op.drop_table(table)
