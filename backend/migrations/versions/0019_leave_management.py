"""Digital home leave, scheduled outing windows, Hostel ID and immutable gate register."""

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    conn = op.get_bind()
    for table in ("leave_events", "leave_requests", "outing_change_requests", "outing_windows"):
        if conn.scalar(sa.text(f"SELECT EXISTS(SELECT FROM public.{table})")):
            raise RuntimeError(
                "Leave or outing history exists. Restore a reviewed backup instead."
            )
        op.drop_table(table)
    op.drop_constraint("ck_students_hostel_member_id_nonempty", "students", type_="check")
    op.drop_constraint("uq_students_hostel_member_id", "students", type_="unique")
    op.drop_column("students", "hostel_member_id")
