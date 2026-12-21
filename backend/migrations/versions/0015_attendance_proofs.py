"""Single-use roll-call proofs."""

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM attendance_proofs)")):
        raise RuntimeError("Attendance evidence exists. Restore a reviewed backup.")
    op.drop_table("attendance_proofs")
