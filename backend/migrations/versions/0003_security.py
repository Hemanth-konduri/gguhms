"""Invalidate legacy credentials and introduce recovery and rate limits."""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("UPDATE otp_codes SET used_at=now() WHERE used_at IS NULL")
    op.execute("UPDATE refresh_tokens SET revoked_at=now() WHERE revoked_at IS NULL")
    op.execute(
        "UPDATE device_change_requests SET status='cancelled', decided_at=now() WHERE status='pending'"
    )
    op.create_index(
        "uq_pending_device",
        "device_change_requests",
        ["student_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.add_column(
        "survey_samples", sa.Column("wifi_unknown", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.execute("UPDATE survey_samples SET wifi_unknown=true WHERE NOT wifi_connected")
    op.create_table(
        "auth_limits",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("started", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "email_changes",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("old_hash", sa.String(64), nullable=False),
        sa.Column("new_hash", sa.String(64), nullable=False),
        sa.Column("expires", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("email_changes")
    op.drop_table("auth_limits")
    op.drop_column("survey_samples", "wifi_unknown")
    op.drop_index("uq_pending_device", table_name="device_change_requests")
