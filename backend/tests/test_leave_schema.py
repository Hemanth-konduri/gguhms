"""L1 tests: Hostel ID uniqueness, outing duplicate prevention, parent verification invariant and RLS."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models import Hostel, LeaveRequest, OutingWindow, Student, User


def test_leave_tables_least_privilege_and_rls():
    with SessionLocal() as db:
        for tbl in ("outing_windows", "outing_change_requests", "leave_requests", "leave_events"):
            assert db.scalar(
                text("SELECT relrowsecurity FROM pg_class WHERE relname = :t"), {"t": tbl}
            )
            assert not db.scalar(text(f"SELECT has_table_privilege('{tbl}', 'DELETE')"))
            assert not db.scalar(text(f"SELECT has_table_privilege('{tbl}', 'TRUNCATE')"))
        # Append-only immutable gate/hostel register
        assert not db.scalar(text("SELECT has_table_privilege('leave_events', 'UPDATE')"))


def test_leave_parent_verification_and_duplicate_outing_constraints(admin, world):
    now = datetime.now(timezone.utc)
    start = now + timedelta(days=1)
    end = start + timedelta(hours=8)
    release = now

    with SessionLocal() as db:
        admin_user = db.query(User).filter(User.role == "super_admin").first()
        hostel = db.query(Hostel).filter(Hostel.id == uuid.UUID(world["a"]["id"])).first()
        student = db.query(Student).filter(Student.user_id == uuid.UUID(world["student"]["id"])).first()

        # Duplicate active category outing window on the same date is blocked
        w1 = OutingWindow(
            id=uuid.uuid4(),
            category="boys",
            outing_date=date.today() + timedelta(days=1),
            starts_at=start,
            ends_at=end,
            release_at=release,
            created_by=admin_user.id,
            created_by_role="chief_warden",
        )
        db.add(w1)
        db.commit()

        w2 = OutingWindow(
            id=uuid.uuid4(),
            category="boys",
            outing_date=w1.outing_date,
            starts_at=start,
            ends_at=end,
            release_at=release,
            created_by=admin_user.id,
            created_by_role="chief_warden",
        )
        db.add(w2)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Approving a leave request WITHOUT parent verification is blocked by the DB itself
        bad_leave = LeaveRequest(
            id=uuid.uuid4(),
            pass_code="HL-TEST-0001",
            student_id=student.user_id,
            hostel_member_id="GGU-H-0001",
            roll_number=student.roll_number,
            hostel_id=hostel.id,
            kind="home_leave",
            departure_at=start,
            expected_return_at=end,
            destination="Home",
            reason="Family visit",
            status="approved",
            parent_verified=False,
        )
        db.add(bad_leave)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
