"""Explicit category and block grants for existing staff roles."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("access_revision", sa.Integer(), nullable=False, server_default="1"))
    op.create_table(
        "chief_categories",
        sa.Column("chief_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("category", sa.String(5), primary_key=True),
        sa.CheckConstraint("category IN ('boys','girls')", name="ck_chief_category"),
    )
    op.create_table(
        "warden_blocks",
        sa.Column("warden_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("block_id", sa.Uuid(), sa.ForeignKey("blocks.id"), primary_key=True),
    )
    # Chief wardens formerly had campus-wide read access. Never infer an
    # unclassified hostel's category from its name.
    op.execute("""INSERT INTO chief_categories (chief_id, category)
        SELECT id, category FROM users CROSS JOIN (VALUES ('boys'),('girls')) AS c(category)
        WHERE role='chief_warden'""")


def downgrade():
    # Older code gives every chief unrestricted access, even with no grant.
    # Refuse to silently widen access on rollback.
    connection = op.get_bind()
    if connection.scalar(
        sa.text(
            "SELECT EXISTS(SELECT 1 FROM users WHERE role='chief_warden') OR EXISTS(SELECT 1 FROM warden_blocks)"
        )
    ):
        raise RuntimeError("Staff scope would be lost. Restore a reviewed pre-migration backup instead.")
    op.drop_table("warden_blocks")
    op.drop_table("chief_categories")
    op.drop_column("users", "access_revision")
