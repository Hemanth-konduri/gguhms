"""rooms

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20 16:00:41.050058

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_unique_constraint("uq_student_hostel", "students", ["user_id", "hostel_id"])
    op.create_table(
        "rooms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("hostel_id", sa.Uuid(), nullable=False),
        sa.Column("block", sa.String(length=20), nullable=False),
        sa.Column("floor", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(length=20), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.CheckConstraint("capacity BETWEEN 0 AND 500", name="ck_room_capacity"),
        sa.CheckConstraint("floor BETWEEN -10 AND 200", name="ck_room_floor"),
        sa.ForeignKeyConstraint(
            ["hostel_id"],
            ["hostels.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("hostel_id", "block", "number", name="uq_room_label"),
        sa.UniqueConstraint("id", "hostel_id", "capacity", name="uq_room_capacity"),
    )
    op.create_table(
        "bed_allocations",
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("hostel_id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("bed", sa.Integer(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("bed BETWEEN 1 AND capacity", name="ck_bed_range"),
        sa.ForeignKeyConstraint(
            ["room_id", "hostel_id", "capacity"],
            ["rooms.id", "rooms.hostel_id", "rooms.capacity"],
            name="fk_room_capacity",
            onupdate="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id", "hostel_id"], ["students.user_id", "students.hostel_id"], name="fk_student_hostel"
        ),
        sa.PrimaryKeyConstraint("student_id"),
        sa.UniqueConstraint("room_id", "bed", name="uq_room_bed"),
    )
    op.create_index(op.f("ix_bed_allocations_hostel_id"), "bed_allocations", ["hostel_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_bed_allocations_hostel_id"), table_name="bed_allocations")
    op.drop_table("bed_allocations")
    op.drop_table("rooms")
    op.drop_constraint("uq_student_hostel", "students", type_="unique")
