"""Block roll calls and immutable opening rosters."""

from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM roll_calls)")):
        raise RuntimeError("Roll-call history exists. Restore a reviewed backup.")
    op.drop_table("roll_members")
    op.drop_table("roll_calls")
