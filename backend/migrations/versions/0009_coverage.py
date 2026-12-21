"""Append-only temporary warden assignments and cancellations."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "warden_coverage",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("warden_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("regular_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("hostel_id", sa.Uuid(), sa.ForeignKey("hostels.id"), nullable=False),
        sa.Column("block", sa.String(20)),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(240), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["hostel_id", "block"], ["blocks.hostel_id", "blocks.code"], name="fk_cover_block"
        ),
        sa.CheckConstraint("ends_at > starts_at AND starts_at >= created_at", name="ck_cover_period"),
        sa.CheckConstraint("regular_id IS NULL OR regular_id <> warden_id", name="ck_cover_regular"),
        sa.CheckConstraint("btrim(reason) <> ''", name="ck_cover_reason"),
    )
    op.create_index("ix_cover_warden_end", "warden_coverage", ["warden_id", "ends_at"])
    op.create_index("ix_cover_hostel_end", "warden_coverage", ["hostel_id", "ends_at"])
    op.create_table(
        "coverage_cancellations",
        sa.Column("coverage_id", sa.Uuid(), sa.ForeignKey("warden_coverage.id"), primary_key=True),
        sa.Column("cancelled_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(240), nullable=False),
        sa.CheckConstraint("btrim(reason) <> ''", name="ck_cover_cancel_reason"),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM warden_coverage)")):
        raise RuntimeError("Coverage history exists. Restore a reviewed backup instead of dropping it.")
    op.drop_table("coverage_cancellations")
    op.drop_table("warden_coverage")
