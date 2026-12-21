"""One attendance decision per frozen roster entry."""

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM attendance_records)")):
        raise RuntimeError("Attendance history exists. Restore a reviewed backup.")
    op.drop_table("attendance_records")
