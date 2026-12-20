"""Versioned boundaries, Wi-Fi policy and one outstanding challenge per student."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "location_rules",
        sa.Column("hostel_id", sa.Uuid(), sa.ForeignKey("hostels.id"), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("polygon", JSONB(), nullable=False),
        sa.Column("bssids", JSONB(), nullable=False),
        sa.Column("max_accuracy_m", sa.Integer(), nullable=False),
        sa.Column("max_age_s", sa.Integer(), nullable=False),
        sa.Column("approved_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "location_challenges",
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.user_id"), primary_key=True),
        sa.Column("nonce", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("hostel_id", sa.Uuid(), sa.ForeignKey("hostels.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("location_challenges")
    op.drop_table("location_rules")
