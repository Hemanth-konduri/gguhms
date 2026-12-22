"""Personal attendance calendar, reviewed corrections and session-bound push preferences."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field, StrictBool
from sqlalchemy import String, and_, cast, delete, select
from sqlalchemy.orm import Session

from .. import push
from ..db import get_db
from ..deps import audit, err, lock_session
from ..lifecycle import lock_user
from ..models import (
    AttendanceRecord,
    AuditLog,
    Correction,
    PushTarget,
    RefreshToken,
    RollCall,
    RollMember,
    Student,
    User,
    now,
)
from . import attendance, location, reports, roll_calls

router = APIRouter(prefix="/student-calendar", tags=["student attendance"])


@router.get("")
def calendar(
    year: int = Query(ge=2000, le=9998),
    month: int = Query(ge=1, le=12),
    user: User = Depends(location.student),
    db: Session = Depends(get_db),
):
    start = datetime(year, month, 1, tzinfo=roll_calls.IST)
    end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=roll_calls.IST)
    final = (
        select(AuditLog.id)
        .where(
            AuditLog.action == "attendance.finalized",
            AuditLog.entity == "roll_call",
            AuditLog.entity_id == cast(RollCall.id, String),
        )
        .exists()
    )
    last = (
        select(Correction.status)
        .where(Correction.call_id == RollCall.id, Correction.student_id == user.id)
        .order_by(Correction.revision.desc())
        .limit(1)
        .scalar_subquery()
    )
    requested = (
        select(Correction.id)
        .where(
            Correction.call_id == RollCall.id,
            Correction.student_id == user.id,
            Correction.revision == AttendanceRecord.revision,
        )
        .exists()
    )
    rows = db.execute(
        select(RollCall, AttendanceRecord.status, AttendanceRecord.revision, final, last, requested)
        .select_from(RollMember)
        .join(RollCall)
        .outerjoin(
            AttendanceRecord,
            and_(
                AttendanceRecord.call_id == RollMember.call_id,
                AttendanceRecord.student_id == RollMember.student_id,
            ),
        )
        .where(
            RollMember.student_id == user.id,
            RollCall.opened_at.is_not(None),
            RollCall.starts_at >= start,
            RollCall.starts_at < end,
        )
        .order_by(RollCall.starts_at.desc())
    )
    totals = dict.fromkeys(reports.COUNTS, 0)
    items = []
    for call, status, revision, done, review, already in rows:
        if done:
            totals[status or "pending"] += 1
        items.append(
            dict(
                id=call.id,
                start=call.starts_at.astimezone(roll_calls.IST).isoformat(),
                status=status or "pending",
                revision=revision,
                finalized=done,
                review=review,
                can_request=bool(done and revision and not already),
            )
        )
    return dict(items=items, totals=reports.summarize(totals))


class Appeal(location.Strict):
    revision: int = Field(strict=True, ge=1)
    reason: str = Field(min_length=1, max_length=300)


@router.post("/requests/{call_id}", status_code=201)
def request_change(
    call_id: UUID,
    body: Appeal,
    request: Request,
    user: User = Depends(location.student),
    db: Session = Depends(get_db),
):
    reason = body.reason.strip()
    if not reason:
        raise err(422, "REQUIRED", "Explain the requested change.")
    lock_user(db, user.id)
    record = db.get(AttendanceRecord, (call_id, user.id), with_for_update=True)
    lock_session(db)
    if not record:
        raise err(404, "UNAVAILABLE", "Record unavailable.")
    if record.revision != body.revision or not attendance.finalized(db, call_id):
        raise err(409, "STALE", "Refresh the calendar and check the finalized decision.")
    item = Correction(student_id=user.id, call_id=call_id, revision=record.revision, reason=reason)
    db.add(item)
    db.flush()
    audit(
        db,
        request,
        user,
        "attendance.requested",
        "correction",
        item.id,
        after={"call": str(call_id), "revision": record.revision},
    )
    db.commit()
    return {"status": "pending"}


@router.get("/requests")
def requests(user: User = Depends(location.admin), db: Session = Depends(get_db)):
    return (
        db.execute(
            select(
                Correction.id,
                User.name,
                Correction.reason,
                Correction.submitted,
                RollCall.starts_at,
                AttendanceRecord.status,
                Correction.revision,
                Student.roll_number,
            )
            .select_from(Correction)
            .join(User, User.id == Correction.student_id)
            .join(Student, Student.user_id == User.id)
            .join(RollCall, RollCall.id == Correction.call_id)
            .join(
                AttendanceRecord,
                and_(
                    AttendanceRecord.student_id == Correction.student_id,
                    AttendanceRecord.call_id == Correction.call_id,
                ),
            )
            .where(Correction.status == "pending")
            .order_by(Correction.submitted)
            .limit(100)
        )
        .mappings()
        .all()
    )


class Review(location.Strict):
    decision: Literal["reject", "present", "late", "leave", "absent"]
    reason: str = Field(min_length=1, max_length=240)


@router.post("/review/{item_id}")
def review(
    item_id: UUID,
    body: Review,
    request: Request,
    user: User = Depends(location.admin),
    db: Session = Depends(get_db),
):
    item = db.get(Correction, item_id)
    if not item:
        raise err(404, "UNAVAILABLE", "Request unavailable.")
    lock_user(db, item.student_id)
    record = db.get(AttendanceRecord, (item.call_id, item.student_id), with_for_update=True)
    db.refresh(item, with_for_update=True)
    lock_session(db)
    if (
        item.status != "pending"
        or item.revision != record.revision
        or not attendance.finalized(db, item.call_id)
    ):
        raise err(409, "STALE", "This request has already changed.")
    if not body.reason.strip() or body.decision == record.status:
        raise err(422, "INVALID", "Give a reason and choose a different status or reject.")
    before = dict(status=record.status, revision=record.revision)
    item.reviewer = user.id
    item.reviewed = now()
    item.decision = body.reason.strip()
    item.status = "rejected" if body.decision == "reject" else "approved"
    if item.status == "approved":
        record.status = body.decision
        record.revision += 1
        record.reason = "Super Admin correction review"
        record.recorded_at = item.reviewed
        record.recorded_by = user.id
    audit(
        db,
        request,
        user,
        "attendance.reviewed",
        "roll_call",
        item.call_id,
        before=before,
        after=dict(
            request_id=str(item.id),
            student_id=str(item.student_id),
            decision=item.status,
            status=record.status,
            revision=record.revision,
        ),
    )
    push.queue(db, item.call_id, f"review-{item.revision}", item.student_id)
    db.commit()
    return dict(status=item.status)


class Preference(location.Strict):
    language: Literal["en", "te", "hi"]
    reminders: StrictBool
    results: StrictBool
    token: str | None = Field(default=None, min_length=20, max_length=4096, pattern=r"^[a-zA-Z0-9_.:-]+$")


@router.get("/preferences")
def preferences(user: User = Depends(location.student), db: Session = Depends(get_db)):
    row = db.get(PushTarget, db.info["auth_session"])
    return dict(
        available=push.enabled(), reminders=bool(row and row.reminders), results=bool(row and row.results)
    )


@router.post("/preferences")
def change(body: Preference, user: User = Depends(location.student), db: Session = Depends(get_db)):
    session = db.info["auth_session"]
    lock_user(db, user.id)
    token = db.get(RefreshToken, session, with_for_update=True, populate_existing=True)
    if not token or token.revoked_at or token.expires_at <= now():
        raise err(401, "SESSION_ENDED", "Sign in again.")
    if not body.reminders and not body.results:
        db.execute(delete(PushTarget).where(PushTarget.session_id == session))
    else:
        if not push.enabled() or not body.token:
            raise err(409, "NO_PUSH", "Push notifications are unavailable.")
        db.execute(
            delete(PushTarget).where(
                PushTarget.session_id.in_(
                    select(RefreshToken.id).where(RefreshToken.user_id == user.id, RefreshToken.id != session)
                )
            )
        )
        push.set_target(db, session, body)
    db.commit()
    return {"saved": True}
