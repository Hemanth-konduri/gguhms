"""Supervised identity checks and appeals."""

from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "identity_reviews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.user_id"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("outcome", sa.String(240)),
        sa.CheckConstraint("kind IN ('manual','appeal','enrollment')", name="ck_review_kind"),
        sa.CheckConstraint(
            "status IN ('pending','confirmed','declined','cancelled')", name="ck_review_status"
        ),
    )
    op.create_index(
        "uq_review_pending",
        "identity_reviews",
        ["student_id"],
        unique=True,
        postgresql_where=sa.text("status='pending'"),
    )

    op.create_table(
        "face_templates",
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.user_id"), primary_key=True),
        sa.Column("consent_id", sa.BigInteger(), sa.ForeignKey("face_consents.id"), nullable=False),
        sa.Column("review_id", sa.Uuid(), sa.ForeignKey("identity_reviews.id"), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "face_challenges",
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.user_id"), primary_key=True),
        sa.Column("consent_id", sa.BigInteger(), sa.ForeignKey("face_consents.id"), nullable=False),
        sa.Column("nonce", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(8), nullable=False),
        sa.Column("poses", sa.String(40), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM identity_reviews)")):
        raise RuntimeError("Identity review history exists. Restore a reviewed backup.")
    op.drop_table("face_challenges")
    op.drop_table("face_templates")
    op.drop_table("identity_reviews")
