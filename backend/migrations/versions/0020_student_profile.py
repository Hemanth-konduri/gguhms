"""Extended student personal and academic profile fields."""

from pathlib import Path

from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    op.drop_column("students", "section")
    op.drop_column("students", "branch")
    op.drop_column("students", "department")
    op.drop_column("students", "academic_year")
    op.drop_column("students", "personal_email")
