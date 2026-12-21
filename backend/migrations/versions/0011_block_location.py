"""Retain hostel rules and add independently versioned block policies."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "block_location_rules",
        sa.Column("block_id", sa.Uuid(), sa.ForeignKey("blocks.id"), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("polygon", JSONB(), nullable=False),
        sa.Column("bssids", JSONB(), nullable=False),
        sa.Column("max_accuracy_m", sa.Integer(), nullable=False),
        sa.Column("max_age_s", sa.Integer(), nullable=False),
        sa.Column("approved_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.add_column("location_challenges", sa.Column("block_id", sa.Uuid()))
    op.create_foreign_key("fk_challenge_block", "location_challenges", "blocks", ["block_id"], ["id"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM block_location_rules)")):
        raise RuntimeError("Block policy history exists. Restore a reviewed backup.")
    op.drop_constraint("fk_challenge_block", "location_challenges", type_="foreignkey")
    op.drop_column("location_challenges", "block_id")
    op.drop_table("block_location_rules")
