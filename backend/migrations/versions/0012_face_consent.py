"""Append-only student biometric consent and withdrawal history."""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "face_consents",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("decision", sa.String(12), nullable=False),
        sa.Column("consent_version", sa.String(20), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("note", sa.String(240)),
        sa.Column("ip", sa.String(45)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('granted','withdrawn')", name="ck_face_consent_decision"),
        sa.CheckConstraint("channel IN ('mobile','admin_recorded')", name="ck_face_consent_channel"),
        sa.CheckConstraint("btrim(consent_version) <> ''", name="ck_face_consent_version"),
    )
    op.create_index("ix_face_consent_student_id", "face_consents", ["student_id", "id"])
    op.create_index("ix_face_consents_created_at", "face_consents", ["created_at"])


def downgrade():
    # Never silently erase legal consent records on rollback.
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM face_consents)")):
        raise RuntimeError("Biometric consent history exists. Restore a reviewed backup instead.")
    op.drop_index("ix_face_consents_created_at", table_name="face_consents")
    op.drop_index("ix_face_consent_student_id", table_name="face_consents")
    op.drop_table("face_consents")
