"""Hostel categories and block identities. Preserve all existing room labels."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("hostels", sa.Column("category", sa.String(5)))
    op.create_check_constraint("ck_hostel_category", "hostels", "category IN ('boys','girls')")
    op.create_table(
        "blocks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("hostel_id", sa.Uuid(), sa.ForeignKey("hostels.id"), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.UniqueConstraint("hostel_id", "code", name="uq_block_code"),
        sa.CheckConstraint("btrim(code) <> '' AND btrim(name) <> ''", name="ck_block_labels"),
        sa.CheckConstraint("revision > 0", name="ck_block_revision"),
    )
    op.create_index("uq_block_name", "blocks", ["hostel_id", sa.text("lower(btrim(name))")], unique=True)
    # Only managed room labels establish blocks. Unassigned student text is not evidence.
    op.execute("""
        INSERT INTO blocks (id, hostel_id, code, name, active, revision)
        SELECT gen_random_uuid(), hostel_id, block, block, true, 1
        FROM rooms GROUP BY hostel_id, block
    """)
    op.create_foreign_key("fk_room_block", "rooms", "blocks", ["hostel_id", "block"], ["hostel_id", "code"])


def downgrade():
    op.drop_constraint("fk_room_block", "rooms", type_="foreignkey")
    op.drop_table("blocks")
    op.drop_constraint("ck_hostel_category", "hostels", type_="check")
    op.drop_column("hostels", "category")
