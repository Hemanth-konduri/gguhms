"""Register each existing floor without rewriting rooms or bed allocations."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "floors",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("hostel_id", sa.Uuid(), nullable=False),
        sa.Column("block", sa.String(20), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["hostel_id", "block"], ["blocks.hostel_id", "blocks.code"], name="fk_floor_block"
        ),
        sa.UniqueConstraint("hostel_id", "block", "level", name="uq_floor_level"),
        sa.CheckConstraint("level BETWEEN -10 AND 200", name="ck_floor_level"),
        sa.CheckConstraint("btrim(name) <> '' AND revision > 0", name="ck_floor_details"),
    )
    op.create_index(
        "uq_floor_name", "floors", ["hostel_id", "block", sa.text("lower(btrim(name))")], unique=True
    )
    op.execute("""
        INSERT INTO floors (id, hostel_id, block, level, name, active, revision)
        SELECT gen_random_uuid(), hostel_id, block, floor,
               CASE WHEN floor = 0 THEN 'Ground floor' ELSE 'Floor ' || floor::text END, true, 1
        FROM rooms GROUP BY hostel_id, block, floor
    """)
    op.create_foreign_key(
        "fk_room_floor", "rooms", "floors", ["hostel_id", "block", "floor"], ["hostel_id", "block", "level"]
    )


def downgrade():
    op.drop_constraint("fk_room_floor", "rooms", type_="foreignkey")
    op.drop_table("floors")
