"""Transactional absence mail. Never retry an ambiguous provider handoff."""

import asyncio
import hmac
import logging
from datetime import timedelta

from sqlalchemy import and_, or_, select, update

from . import notify
from .config import settings
from .db import SessionLocal
from .models import (
    AbsenceMail,
    AbsencePolicy,
    AttendanceRecord,
    Block,
    ChiefCategory,
    Coverage,
    CoverageCancellation,
    Guardian,
    Hostel,
    LeaveRequest,
    RollCall,
    Student,
    User,
    WardenBlock,
    WardenHostel,
    now,
)
from .routers.roll_calls import IST


def policy(db):
    return db.scalar(select(AbsencePolicy).order_by(AbsencePolicy.revision.desc()).limit(1))


def staff(db, block, hostel, stamp):
    whole = select(WardenHostel.warden_id).where(WardenHostel.hostel_id == hostel.id)
    assigned = select(WardenBlock.warden_id).where(WardenBlock.block_id == block.id)
    temporary = select(Coverage.warden_id).where(
        Coverage.hostel_id == hostel.id,
        or_(Coverage.block.is_(None), Coverage.block == block.code),
        Coverage.starts_at <= stamp,
        Coverage.ends_at > stamp,
        ~Coverage.id.in_(select(CoverageCancellation.coverage_id)),
    )
    chiefs = select(ChiefCategory.chief_id).where(ChiefCategory.category == hostel.category)
    return select(User).where(
        User.status == "active",
        or_(
            User.role == "super_admin",
            and_(User.role == "chief_warden", User.id.in_(chiefs)),
            and_(
                User.role == "warden", or_(User.id.in_(whole), User.id.in_(assigned), User.id.in_(temporary))
            ),
        ),
    )


def fingerprint(address):
    return hmac.digest(
        settings.jwt_secret.encode(), ("absence-mail:" + address.strip().lower()).encode(), "sha256"
    ).hex()


def absent(call):
    return select(AttendanceRecord.student_id).where(
        AttendanceRecord.call_id == call.id, AttendanceRecord.status == "absent"
    )


def on_approved_leave(call, block):
    return select(LeaveRequest.student_id).where(
        LeaveRequest.status.in_(("approved", "out")),
        LeaveRequest.hostel_id == block.hostel_id,
        LeaveRequest.block == block.code,
        LeaveRequest.departure_at < call.ends_at,
        LeaveRequest.expected_return_at > call.starts_at,
    )


def residents(call, block):
    # Suppress absentee emails for students with an approved or active leave/outing pass.
    return (
        select(User, Guardian.email)
        .join(Student, Student.user_id == User.id)
        .outerjoin(Guardian, Guardian.student_id == User.id)
        .where(
            User.id.in_(absent(call)),
            ~User.id.in_(on_approved_leave(call, block)),
            User.status == "active",
            User.role == "student",
            Student.left_on.is_(None),
            Student.block == block.code,
            Student.hostel_id == block.hostel_id,
        )
    )


def enqueue(db, call):
    rule = policy(db)
    if not rule or not rule.recipients or not db.scalar(absent(call).limit(1)):
        return
    stamp = now()
    block = db.get(Block, call.block_id)
    hostel = db.get(Hostel, block.hostel_id)

    def add(kind, uid, address):
        db.add(
            AbsenceMail(
                call_id=call.id,
                recipient_id=uid,
                kind=kind,
                fingerprint=fingerprint(address) if address else "",
                policy=rule.revision,
                due=stamp + timedelta(minutes=rule.delay),
                state="queued" if address else "skipped",
            )
        )

    if {"student", "guardian"}.intersection(rule.recipients):
        for student, guardian in db.execute(residents(call, block)):
            if "student" in rule.recipients:
                add("student", student.id, student.email)
            if "guardian" in rule.recipients:
                same = (
                    guardian
                    and "student" in rule.recipients
                    and guardian.lower() == (student.email or "").lower()
                )
                add("guardian", student.id, None if same else guardian)
    for person in db.scalars(staff(db, block, hostel, stamp).where(User.role.in_(rule.recipients))):
        add(person.role, person.id, person.email)


def prepare(db, job):
    rule = policy(db)
    call = db.get(RollCall, job.call_id)
    block = db.get(Block, call.block_id)
    hostel = db.get(Hostel, block.hostel_id)
    if (
        not rule
        or job.policy != rule.revision
        or job.kind not in rule.recipients
        or not hostel.active
        or not block.active
        or now() > job.due + timedelta(hours=24)
    ):
        return None
    when = call.starts_at.astimezone(IST).strftime("%d %b %Y at %H:%M IST")
    if job.kind in ("student", "guardian"):
        row = db.execute(residents(call, block).where(User.id == job.recipient_id)).first()
        if not row:
            return None
        student, guardian = row
        address = guardian if job.kind == "guardian" else student.email
        who = "You were" if job.kind == "student" else f"{student.name} was"
        content = f"{who} recorded absent for the hostel roll call on {when}. Please contact the warden if this entry needs review."
    else:
        person = db.scalar(
            staff(db, block, hostel, now()).where(User.id == job.recipient_id, User.role == job.kind)
        )
        if not person or not db.scalar(absent(call).limit(1)):
            return None
        address = person.email
        content = f"Absences were recorded at {hostel.name}, {block.name} on {when}. Sign in to the staff portal and open Reports to review the latest roster."
    if not address or not hmac.compare_digest(job.fingerprint, fingerprint(address)):
        return None
    return address, "GGU Hostels | Attendance notice", content


def process_one():
    with SessionLocal() as db:
        job = db.scalar(
            select(AbsenceMail)
            .where(AbsenceMail.state == "queued", AbsenceMail.due <= now())
            .order_by(AbsenceMail.due, AbsenceMail.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return False
        # Commit the reservation before any network I/O. A crash cannot cause a resend.
        job.state = "sending"
        job.updated = now()
        db.commit()
        message = prepare(db, job)
        db.commit()
        if not message:
            job.state = "cancelled"
        else:
            job.attempts += 1
            try:
                notify.deliver(*message)
            except notify.Rejected:
                job.state = "rejected" if job.attempts >= 3 else "queued"
                job.due = now() + timedelta(minutes=5 * job.attempts)
            except Exception:
                job.state = "unknown"
            else:
                job.state = "accepted"
        job.updated = now()
        db.commit()
        return True


def sweep(stop=None):
    with SessionLocal() as db:
        db.execute(
            update(AbsenceMail)
            .where(AbsenceMail.state == "sending", AbsenceMail.updated < now() - timedelta(minutes=15))
            .values(state="unknown", updated=now())
        )
        db.commit()
    for _ in range(25):
        if (stop and stop.is_set()) or not process_one():
            break


async def run(stop):
    while not stop.is_set():
        try:
            await asyncio.to_thread(sweep, stop)
        except Exception:
            logging.getLogger(__name__).error("Absence mail processing interrupted")
        try:
            await asyncio.wait_for(stop.wait(), timeout=30)
        except asyncio.TimeoutError:
            pass
