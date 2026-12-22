"""L2: Digital Home Leave & Scheduled Outing Management API.

Key invariants:
  - Primary student identifier is students.hostel_member_id (Hostel ID).
  - Parent call verification is REQUIRED for both Home Leave and Outings.
  - Students only see outing slips after a Warden/Chief Warden releases an outing window.
  - Chief Warden windows cannot be edited/cancelled directly by Wardens (change requests only).
  - Duplicate active outing windows for the same scope + date are blocked.
"""

import hashlib
import hmac
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import audit, err, require_roles, scope
from ..lifecycle import lock_user, throttle
from ..models import (
    STAFF_ROLES,
    Block,
    ChiefCategory,
    Hostel,
    LeaveEvent,
    LeaveRequest,
    OutingChangeRequest,
    OutingWindow,
    Student,
    User,
    now,
)

IST = timezone(timedelta(hours=5, minutes=30))
router = APIRouter(prefix="/leaves", tags=["leaves"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _clean_text(v: str | None) -> str | None:
    if v is not None and not v.isprintable():
        raise ValueError("Invalid characters")
    return v or None


def _to_utc(v: datetime | None) -> datetime | None:
    return v.astimezone(timezone.utc) if v is not None else None


def _qr_token(req_id: uuid.UUID, pass_code: str) -> str:
    """Derive a signed, unforgeable QR token without storing plaintext secrets in the DB."""
    msg = f"ggu-leave-pass:{req_id}:{pass_code}".encode()
    sig = hmac.new(settings.jwt_secret.encode(), msg, hashlib.sha256).hexdigest()
    return f"{pass_code}.{sig[:32]}"


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _pass_code(kind: str, stamp: datetime) -> str:
    prefix = "HL" if kind == "home_leave" else "OT"
    return f"{prefix}-{stamp.strftime('%y%m%d')}-{secrets.token_hex(4).upper()}"


def _log_event(db: Session, request_id: uuid.UUID, event: str, actor: User, note: str | None = None):
    db.add(
        LeaveEvent(
            request_id=request_id,
            event=event,
            actor_id=actor.id,
            actor_role=actor.role,
            note=note,
            at=now(),
        )
    )


def _student_matches_window(window: OutingWindow, student: Student, hostel: Hostel) -> bool:
    if window.status != "scheduled":
        return False
    if window.hostel_id is not None:
        if window.hostel_id != student.hostel_id:
            return False
        if window.block is not None and window.block != student.block:
            return False
        return True
    return window.category is not None and window.category == hostel.category


def _window_stats(db: Session, window_id: uuid.UUID, stamp: datetime, user: User) -> dict:
    rows = list(
        db.execute(
            select(LeaveRequest.status, LeaveRequest.late_return, LeaveRequest.expected_return_at).where(
                LeaveRequest.outing_window_id == window_id, scope(user, db).predicate(LeaveRequest)
            )
        )
    )
    stats = {
        "total_requests": len(rows),
        "pending": 0,
        "approved": 0,
        "out": 0,
        "returned": 0,
        "late_returns": 0,
        "overdue": 0,
        "rejected": 0,
        "cancelled": 0,
    }
    for st, late, expected in rows:
        if st in stats:
            stats[st] += 1
        if st == "returned" and late:
            stats["late_returns"] += 1
        if st == "out" and expected < stamp:
            stats["overdue"] += 1
    return stats


def _window_out(db: Session, w: OutingWindow, user: User, stamp: datetime, include_stats: bool = True):
    locked = user.role == "warden" and w.created_by_role in ("chief_warden", "super_admin")
    payload = {
        "id": w.id,
        "category": w.category,
        "hostel_id": w.hostel_id,
        "block": w.block,
        "outing_date": w.outing_date,
        "starts_at": w.starts_at,
        "ends_at": w.ends_at,
        "release_at": w.release_at,
        "released": w.release_at <= stamp,
        "repeat_weekly": w.repeat_weekly,
        "status": w.status,
        "created_by_role": w.created_by_role,
        "locked_for_warden": locked,
        "note": w.note,
        "revision": w.revision,
        "created_at": w.created_at,
    }
    if include_stats:
        payload["stats"] = _window_stats(db, w.id, stamp, user)
    return payload


def _leave_out(r: LeaveRequest, name: str | None, stamp: datetime, include_events: bool = False, events=()):
    overdue = r.status == "out" and r.expected_return_at < stamp
    data = {
        "id": r.id,
        "pass_code": r.pass_code,
        "student_id": r.student_id,
        "student_name": name,
        "hostel_member_id": r.hostel_member_id,
        "roll_number": r.roll_number,
        "hostel_id": r.hostel_id,
        "block": r.block,
        "kind": r.kind,
        "outing_window_id": r.outing_window_id,
        "departure_at": r.departure_at,
        "expected_return_at": r.expected_return_at,
        "destination": r.destination,
        "reason": r.reason,
        "status": r.status,
        "overdue": overdue,
        "parent_verified": r.parent_verified,
        "parent_verified_at": r.parent_verified_at,
        "decided_at": r.decided_at,
        "decision_note": r.decision_note,
        "checked_out_at": r.checked_out_at,
        "checked_in_at": r.checked_in_at,
        "late_return": r.late_return,
        "revision": r.revision,
        "created_at": r.created_at,
    }
    if include_events:
        data["events"] = [
            {"id": e.id, "event": e.event, "actor_role": e.actor_role, "note": e.note, "at": e.at}
            for e in events
        ]
    return data


# ---- Schemas -----------------------------------------------------------------


class OutingCreateIn(Strict):
    category: Literal["boys", "girls"] | None = None
    hostel_id: uuid.UUID | None = None
    block: str | None = Field(default=None, max_length=20)
    outing_date: date
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    release_at: AwareDatetime | None = None
    repeat_weekly: bool = False
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def check_note(cls, v):
        return _clean_text(v)


class OutingPatchIn(Strict):
    expected_revision: int = Field(ge=1, strict=True)
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    release_at: AwareDatetime | None = None
    status: Literal["scheduled", "cancelled"] | None = None
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def check_note(cls, v):
        return _clean_text(v)


class ProposedTimes(Strict):
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    release_at: AwareDatetime


class OutingChangeRequestIn(Strict):
    request_type: Literal["edit", "cancel"]
    reason: str = Field(min_length=1, max_length=240)
    proposed_changes: ProposedTimes | None = None

    @field_validator("reason")
    @classmethod
    def check_reason(cls, v):
        cleaned = _clean_text(v)
        if not cleaned:
            raise ValueError("Reason required")
        return cleaned


class OutingChangeDecisionIn(Strict):
    approve: bool = Field(strict=True)
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def check_note(cls, v):
        return _clean_text(v)


class LeaveCreateIn(Strict):
    kind: Literal["home_leave", "outing"]
    outing_window_id: uuid.UUID | None = None
    departure_at: AwareDatetime
    expected_return_at: AwareDatetime
    destination: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=1, max_length=240)

    @field_validator("destination", "reason")
    @classmethod
    def check_text(cls, v):
        cleaned = _clean_text(v)
        if not cleaned:
            raise ValueError("Field required")
        return cleaned


class CancelIn(Strict):
    expected_revision: int = Field(ge=1, strict=True)
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def check_note(cls, v):
        return _clean_text(v)


class ParentVerifyIn(Strict):
    expected_revision: int = Field(ge=1, strict=True)
    verified: bool = Field(strict=True)
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def check_note(cls, v):
        return _clean_text(v)


class LeaveDecisionIn(Strict):
    expected_revision: int = Field(ge=1, strict=True)
    approve: bool = Field(strict=True)
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def check_note(cls, v):
        return _clean_text(v)


# ---- Outing Windows ----------------------------------------------------------


def visible_window(db, user):
    access = scope(user, db)
    if access.unrestricted:
        return True
    ids = access.visible()
    cats = select(Hostel.category).where(Hostel.id.in_(ids))
    if user.role == "chief_warden":
        cats = select(ChiefCategory.category).where(ChiefCategory.chief_id == user.id)
    return or_(
        access.predicate(OutingWindow),
        OutingWindow.hostel_id.in_(ids) & OutingWindow.block.is_(None),
        OutingWindow.hostel_id.is_(None) & OutingWindow.category.in_(cats),
    )


def cancel_unused(db, window, actor):
    for leave in db.scalars(
        select(LeaveRequest)
        .where(LeaveRequest.outing_window_id == window.id, LeaveRequest.status.in_(("pending", "approved")))
        .order_by(LeaveRequest.id)
        .with_for_update()
    ):
        leave.status = "cancelled"
        leave.revision += 1
        leave.pass_hash = None
        _log_event(db, leave.id, "cancelled", actor, "Outing cancelled")


def eligible(db, leave, stamp):
    student = db.get(Student, leave.student_id, populate_existing=True)
    person = db.get(User, leave.student_id, populate_existing=True)
    hostel = db.get(Hostel, leave.hostel_id)
    if (
        not student
        or student.left_on
        or person.status != "active"
        or not hostel.active
        or student.hostel_id != leave.hostel_id
        or student.block != leave.block
        or student.hostel_member_id != leave.hostel_member_id
        or leave.expected_return_at <= stamp
    ):
        raise err(409, "STALE_PASS", "Review this student's current placement and pass dates.")
    phone = (student.parent_phone or "").strip()
    if not 7 <= sum(char in "0123456789" for char in phone) <= 15 or any(
        char not in "0123456789+()- " for char in phone
    ):
        raise err(409, "GUARDIAN_REQUIRED", "Ask hostel staff to register a valid guardian number first.")
    if leave.outing_window_id:
        window = db.get(OutingWindow, leave.outing_window_id)
        if (
            not window
            or not _student_matches_window(window, student, hostel)
            or window.release_at > stamp
            or leave.departure_at < window.starts_at
            or leave.expected_return_at > window.ends_at
        ):
            raise err(409, "INVALID_OUTING", "This outing is no longer available.")


@router.get("/outings")
def list_outing_windows(
    status: Literal["scheduled", "cancelled"] | None = None,
    user: User = Depends(require_roles(*STAFF_ROLES, "student")),
    db: Session = Depends(get_db),
):
    stamp = now()
    if user.role == "student":
        student = db.get(Student, user.id)
        if student is None or student.left_on is not None:
            return []
        hostel = db.get(Hostel, student.hostel_id)
        if hostel is None:
            return []
        rows = list(
            db.scalars(
                select(OutingWindow)
                .where(
                    OutingWindow.status == "scheduled",
                    OutingWindow.release_at <= stamp,
                    OutingWindow.ends_at > stamp,
                )
                .order_by(OutingWindow.outing_date, OutingWindow.starts_at)
            )
        )
        return [
            _window_out(db, w, user, stamp, include_stats=False)
            for w in rows
            if _student_matches_window(w, student, hostel)
        ]

    q = select(OutingWindow).order_by(OutingWindow.outing_date.desc(), OutingWindow.starts_at.desc())
    if status:
        q = q.where(OutingWindow.status == status)
    q = q.where(visible_window(db, user))
    return [_window_out(db, w, user, stamp, include_stats=True) for w in db.scalars(q)]


@router.post("/outings", status_code=201)
def create_outing_window(
    body: OutingCreateIn,
    request: Request,
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    stamp = now()
    starts_at = _to_utc(body.starts_at)
    ends_at = _to_utc(body.ends_at)
    release_at = _to_utc(body.release_at) or stamp
    dates = [body.outing_date + timedelta(weeks=i) for i in range(4 if body.repeat_weekly else 1)]
    if (
        ends_at <= stamp
        or starts_at.astimezone(IST).date() != body.outing_date
        or ends_at <= starts_at
        or release_at > starts_at
    ):
        raise err(400, "INVALID_WINDOW", "Ensure return is after departure and release is before departure.")

    category = body.category
    hostel_id = body.hostel_id
    block = body.block.upper().strip() if body.block else None

    if user.role == "warden":
        if not hostel_id:
            raise err(400, "HOSTEL_REQUIRED", "Wardens must select a hostel.")
        scope(user, db).check(hostel_id, block)
        hostel = db.get(Hostel, hostel_id)
        if not hostel or not hostel.active:
            raise err(400, "HOSTEL_UNKNOWN", "Select an active hostel.")
        category = hostel.category
        # Block warden creation if a Chief Warden / Super Admin already scheduled this category date.
        chief_exists = db.scalar(
            select(OutingWindow.id).where(
                OutingWindow.status == "scheduled",
                OutingWindow.outing_date.in_(dates),
                OutingWindow.hostel_id.is_(None),
                OutingWindow.category == hostel.category,
                OutingWindow.created_by_role.in_(("chief_warden", "super_admin")),
            )
        )
        if chief_exists:
            raise err(
                409,
                "CHIEF_WINDOW_EXISTS",
                "A Chief Warden outing already exists for this date. Submit a change request instead.",
            )
    elif user.role == "chief_warden":
        allowed_cats = set(
            db.scalars(select(ChiefCategory.category).where(ChiefCategory.chief_id == user.id))
        )
        if hostel_id:
            hostel = db.get(Hostel, hostel_id)
            if not hostel or hostel.category not in allowed_cats:
                raise err(403, "FORBIDDEN_CATEGORY", "This hostel is outside your assigned category.")
            category = hostel.category
        elif not category or category not in allowed_cats:
            raise err(403, "FORBIDDEN_CATEGORY", "Choose one of your assigned categories.")
    else:
        if not category and not hostel_id:
            raise err(400, "SCOPE_REQUIRED", "Choose a category or hostel.")
        if hostel_id:
            hostel = db.get(Hostel, hostel_id)
            if not hostel:
                raise err(400, "HOSTEL_UNKNOWN", "Hostel not found.")
            category = hostel.category

    if block and not hostel_id:
        raise err(422, "INVALID_SCOPE", "Select the hostel for this block.")
    if hostel_id and not hostel.active:
        raise err(409, "HOSTEL_INACTIVE", "Select an active hostel.")
    if block and hostel_id:
        blk = db.scalar(
            select(Block.id).where(Block.hostel_id == hostel_id, Block.code == block, Block.active)
        )
        if not blk:
            raise err(400, "BLOCK_UNKNOWN", "Block not found in this hostel.")

    window = OutingWindow(
        category=category,
        hostel_id=hostel_id,
        block=block,
        outing_date=body.outing_date,
        starts_at=starts_at,
        ends_at=ends_at,
        release_at=release_at,
        repeat_weekly=body.repeat_weekly,
        status="scheduled",
        created_by=user.id,
        created_by_role=user.role,
        note=body.note,
        revision=1,
        created_at=stamp,
    )
    db.add(window)
    for day in dates[1:]:
        offset = day - body.outing_date
        extra = OutingWindow(
            category=category,
            hostel_id=hostel_id,
            block=block,
            outing_date=day,
            starts_at=starts_at + offset,
            ends_at=ends_at + offset,
            release_at=release_at + offset,
            repeat_weekly=True,
            created_by=user.id,
            created_by_role=user.role,
            note=body.note,
            id=uuid.uuid4(),
        )
        db.add(extra)
        audit(
            db,
            request,
            user,
            "outing.created",
            "outing_window",
            extra.id,
            after={"outing_date": str(day), "repeat_weekly": True},
        )
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise err(
            409, "DUPLICATE_OUTING", "An outing window already exists for this scope and date."
        ) from None
    audit(
        db,
        request,
        user,
        "outing.created",
        "outing_window",
        window.id,
        after={
            "outing_date": str(window.outing_date),
            "category": category,
            "repeat_weekly": window.repeat_weekly,
        },
    )
    db.commit()
    return _window_out(db, window, user, stamp)


@router.patch("/outings/{window_id}")
def update_outing_window(
    window_id: uuid.UUID,
    body: OutingPatchIn,
    request: Request,
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    window = db.scalar(select(OutingWindow).where(OutingWindow.id == window_id).with_for_update())
    if not window:
        raise err(404, "NOT_FOUND", "Outing window not found.")
    if window.revision != body.expected_revision:
        raise err(409, "STALE_WINDOW", "Outing window changed. Refresh before saving.")
    if user.role == "warden":
        if window.created_by_role in ("chief_warden", "super_admin"):
            raise err(
                403,
                "CHIEF_OWNED_WINDOW",
                "Only a Chief Warden or Super Admin can edit this outing. Submit a change request instead.",
            )
        if not window.hostel_id:
            raise err(403, "FORBIDDEN", "Cannot modify a category-wide outing.")
        scope(user, db).check(window.hostel_id, window.block)
    elif user.role == "chief_warden":
        allowed_cats = set(
            db.scalars(select(ChiefCategory.category).where(ChiefCategory.chief_id == user.id))
        )
        if window.category not in allowed_cats or not db.scalar(
            select(OutingWindow.id).where(OutingWindow.id == window.id, visible_window(db, user))
        ):
            raise err(403, "FORBIDDEN_CATEGORY", "This outing is outside your assigned category.")

    changes = body.model_dump(exclude_unset=True, exclude={"expected_revision"})
    if (
        window.status != "scheduled"
        or not changes
        or any(v is None and k != "note" for k, v in changes.items())
    ):
        raise err(422, "INVALID_CHANGE", "Only scheduled windows can be changed. Supply valid values.")
    if changes.get("status") == "cancelled":
        cancel_unused(db, window, user)
    elif changes.keys() & {"starts_at", "ends_at", "release_at"} and db.scalar(
        select(LeaveRequest.id).where(
            LeaveRequest.outing_window_id == window.id,
            LeaveRequest.status.in_(("pending", "approved", "out")),
        )
    ):
        raise err(409, "ACTIVE_REQUESTS", "This outing has requests. Cancel and reschedule instead.")
    for key in ("starts_at", "ends_at", "release_at"):
        if key in changes and changes[key] is not None:
            changes[key] = _to_utc(changes[key])
    for key, value in changes.items():
        setattr(window, key, value)
    if (
        window.ends_at <= window.starts_at
        or window.release_at > window.starts_at
        or (window.status == "scheduled" and window.starts_at.astimezone(IST).date() != window.outing_date)
    ):
        raise err(400, "INVALID_WINDOW", "Ensure return is after departure and release is before departure.")
    window.revision += 1
    audit(
        db,
        request,
        user,
        "outing.cancelled" if window.status == "cancelled" else "outing.updated",
        "outing_window",
        window.id,
        after={"status": window.status, "revision": window.revision},
    )
    db.commit()
    return _window_out(db, window, user, now())


@router.post("/outings/{window_id}/change-requests", status_code=201)
def request_outing_change(
    window_id: uuid.UUID,
    body: OutingChangeRequestIn,
    request: Request,
    user: User = Depends(require_roles("warden")),
    db: Session = Depends(get_db),
):
    window = db.get(OutingWindow, window_id)
    if not window:
        raise err(404, "NOT_FOUND", "Outing window not found.")
    if not db.scalar(select(OutingWindow.id).where(OutingWindow.id == window_id, visible_window(db, user))):
        raise err(403, "FORBIDDEN", "This outing is outside your assignment.")
    if window.status != "scheduled" or window.created_by_role not in ("chief_warden", "super_admin"):
        raise err(409, "INVALID_WINDOW", "Choose a scheduled Chief Warden or Super Admin outing.")
    if (body.request_type == "edit") != bool(body.proposed_changes):
        raise err(422, "INVALID_PROPOSAL", "Provide proposed times for an edit only.")
    proposal = body.proposed_changes.model_dump(mode="json") if body.proposed_changes else {}
    proposal["expected_revision"] = window.revision
    req = OutingChangeRequest(
        window_id=window.id,
        requested_by=user.id,
        request_type=body.request_type,
        reason=body.reason,
        proposed_changes=proposal,
        status="pending",
        created_at=now(),
    )
    db.add(req)
    audit(
        db,
        request,
        user,
        "outing.change_requested",
        "outing_window",
        window.id,
        after={"type": body.request_type},
    )
    db.commit()
    return {"id": req.id, "window_id": req.window_id, "status": req.status, "request_type": req.request_type}


@router.get("/outings/change-requests")
def list_outing_change_requests(
    status: Literal["pending", "approved", "rejected"] | None = "pending",
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    q = (
        select(OutingChangeRequest, User.name.label("requester_name"))
        .join(User, User.id == OutingChangeRequest.requested_by)
        .order_by(OutingChangeRequest.created_at.desc())
    )
    if status:
        q = q.where(OutingChangeRequest.status == status)
    if user.role == "warden":
        q = q.join(OutingWindow, OutingWindow.id == OutingChangeRequest.window_id).where(
            OutingChangeRequest.requested_by == user.id, visible_window(db, user)
        )
    elif user.role == "chief_warden":
        allowed_cats = set(
            db.scalars(select(ChiefCategory.category).where(ChiefCategory.chief_id == user.id))
        )
        q = q.join(OutingWindow, OutingWindow.id == OutingChangeRequest.window_id).where(
            OutingWindow.category.in_(allowed_cats), visible_window(db, user)
        )
    return [
        {
            "id": r.id,
            "window_id": r.window_id,
            "requested_by": r.requested_by,
            "requester_name": name,
            "request_type": r.request_type,
            "reason": r.reason,
            "proposed_changes": r.proposed_changes,
            "status": r.status,
            "decision_note": r.decision_note,
            "created_at": r.created_at,
        }
        for r, name in db.execute(q)
    ]


@router.post("/outings/change-requests/{req_id}/decision")
def decide_outing_change(
    req_id: uuid.UUID,
    body: OutingChangeDecisionIn,
    request: Request,
    user: User = Depends(require_roles("super_admin", "chief_warden")),
    db: Session = Depends(get_db),
):
    req = db.scalar(select(OutingChangeRequest).where(OutingChangeRequest.id == req_id).with_for_update())
    if not req:
        raise err(404, "NOT_FOUND", "Change request not found.")
    if req.status != "pending":
        raise err(409, "ALREADY_DECIDED", "This request has already been decided.")
    window = db.scalar(select(OutingWindow).where(OutingWindow.id == req.window_id).with_for_update())
    if user.role == "chief_warden":
        allowed_cats = set(
            db.scalars(select(ChiefCategory.category).where(ChiefCategory.chief_id == user.id))
        )
        if (
            not window
            or window.category not in allowed_cats
            or not db.scalar(
                select(OutingWindow.id).where(OutingWindow.id == window.id, visible_window(db, user))
            )
        ):
            raise err(403, "FORBIDDEN_CATEGORY", "Outside your assigned category.")
    if body.approve:
        if (
            not window
            or window.status != "scheduled"
            or (req.proposed_changes or {}).get("expected_revision") != window.revision
        ):
            raise err(409, "STALE_WINDOW", "The outing changed. Request a fresh review.")
        if req.request_type == "edit":
            if db.scalar(
                select(LeaveRequest.id).where(
                    LeaveRequest.outing_window_id == window.id,
                    LeaveRequest.status.in_(("pending", "approved", "out")),
                )
            ):
                raise err(
                    409, "ACTIVE_REQUESTS", "Cancel and reschedule an outing that already has requests."
                )
            proposed = req.proposed_changes
            start, end, release = [
                datetime.fromisoformat(proposed[key]) for key in ("starts_at", "ends_at", "release_at")
            ]
            if (
                not release <= start < end
                or end <= now()
                or start.astimezone(IST).date() != window.outing_date
            ):
                raise err(422, "INVALID_TIMES", "Check the outing date and proposed times.")
            window.starts_at, window.ends_at, window.release_at = start, end, release
            window.revision += 1
    req.status = "approved" if body.approve else "rejected"
    req.decided_by = user.id
    req.decided_at = now()
    req.decision_note = body.note
    if body.approve and window and req.request_type == "cancel":
        cancel_unused(db, window, user)
        window.status = "cancelled"
        window.revision += 1
    audit(db, request, user, f"outing.change_{req.status}", "outing_window", req.window_id)
    db.commit()
    return {"id": req.id, "status": req.status, "window_status": window.status if window else None}


# ---- Leave & Outing Requests -------------------------------------------------


@router.post("/requests", status_code=201)
def submit_leave_request(
    body: LeaveCreateIn,
    request: Request,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    throttle(db, request, "leave-submit", str(user.id), 10)
    stamp = now()
    dep = _to_utc(body.departure_at)
    ret = _to_utc(body.expected_return_at)
    if dep < stamp or ret <= dep:
        raise err(400, "INVALID_PERIOD", "Expected return must be after departure.")

    lock_user(db, user.id)
    student = db.get(Student, user.id, populate_existing=True)
    if not student or student.left_on is not None:
        raise err(403, "INACTIVE_STUDENT", "Active student record required.")
    hostel = db.get(Hostel, student.hostel_id)
    if not hostel or not hostel.active:
        raise err(400, "HOSTEL_UNKNOWN", "Active student hostel required.")

    if body.kind == "outing":
        if not body.outing_window_id:
            raise err(400, "OUTING_WINDOW_REQUIRED", "Select a released outing window.")
        window = db.get(OutingWindow, body.outing_window_id, with_for_update={"read": True})
        if not window or window.release_at > stamp or not _student_matches_window(window, student, hostel):
            raise err(403, "OUTING_NOT_AVAILABLE", "This outing window is not available for your hostel.")
        if dep < window.starts_at or ret > window.ends_at:
            raise err(400, "OUTSIDE_CURFEW", "Outing times must fall within the scheduled outing window.")
        existing = db.scalar(
            select(LeaveRequest.id).where(
                LeaveRequest.student_id == student.user_id,
                LeaveRequest.outing_window_id == window.id,
                LeaveRequest.status.in_(("pending", "approved", "out")),
            )
        )
        if existing:
            raise err(409, "DUPLICATE_REQUEST", "You already have an active request for this outing.")
    elif body.outing_window_id is not None:
        raise err(400, "INVALID_WINDOW", "Home leave must not reference an outing window.")

    if db.scalar(
        select(LeaveRequest.id).where(
            LeaveRequest.student_id == user.id,
            LeaveRequest.status.in_(("pending", "approved", "out")),
            LeaveRequest.departure_at < ret,
            LeaveRequest.expected_return_at > dep,
        )
    ):
        raise err(409, "OVERLAP", "An existing request overlaps these dates.")
    leave = LeaveRequest(
        pass_code=_pass_code(body.kind, stamp),
        student_id=student.user_id,
        hostel_member_id=student.hostel_member_id,
        roll_number=student.roll_number,
        hostel_id=student.hostel_id,
        block=student.block,
        kind=body.kind,
        outing_window_id=body.outing_window_id,
        departure_at=dep,
        expected_return_at=ret,
        destination=body.destination,
        reason=body.reason,
        status="pending",
        revision=1,
        created_at=stamp,
    )
    db.add(leave)
    db.flush()
    _log_event(db, leave.id, "submitted", user)
    audit(
        db,
        request,
        user,
        "leave.submitted",
        "leave_request",
        leave.id,
        after={"kind": leave.kind, "pass_code": leave.pass_code, "hostel_member_id": leave.hostel_member_id},
    )
    db.commit()
    return _leave_out(leave, user.name, stamp)


@router.get("/requests/mine")
def list_my_leaves(
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    stamp = now()
    rows = list(
        db.scalars(
            select(LeaveRequest)
            .where(LeaveRequest.student_id == user.id)
            .order_by(LeaveRequest.created_at.desc())
            .limit(50)
        )
    )
    return [_leave_out(r, user.name, stamp) for r in rows]


@router.get("/requests/{req_id}/qr")
def get_leave_qr(
    req_id: uuid.UUID,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    leave = db.get(LeaveRequest, req_id)
    if not leave or leave.student_id != user.id:
        raise err(404, "NOT_FOUND", "Leave request not found.")
    if leave.status == "approved":
        eligible(db, leave, now())
    if leave.status not in ("approved", "out"):
        raise err(409, "PASS_NOT_ACTIVE", "QR gate pass is only available for approved or active passes.")
    token = _qr_token(leave.id, leave.pass_code)
    if not leave.pass_hash or not hmac.compare_digest(leave.pass_hash, _hash_token(token)):
        raise err(409, "PASS_EXPIRED", "Ask the warden to review this pass.")
    return {
        "pass_code": leave.pass_code,
        "hostel_member_id": leave.hostel_member_id,
        "roll_number": leave.roll_number,
        "qr_token": token,
        "status": leave.status,
    }


@router.post("/requests/{req_id}/cancel")
def cancel_my_leave(
    req_id: uuid.UUID,
    body: CancelIn,
    request: Request,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    leave = db.scalar(select(LeaveRequest).where(LeaveRequest.id == req_id).with_for_update())
    if not leave or leave.student_id != user.id:
        raise err(404, "NOT_FOUND", "Leave request not found.")
    if leave.revision != body.expected_revision:
        raise err(409, "STALE_REQUEST", "Request changed. Refresh and try again.")
    if leave.status not in ("pending", "approved"):
        raise err(409, "CANNOT_CANCEL", "Only pending or not-yet-departed passes can be cancelled.")
    leave.status = "cancelled"
    leave.pass_hash = None
    leave.revision += 1
    _log_event(db, leave.id, "cancelled", user, body.note)
    audit(db, request, user, "leave.cancelled", "leave_request", leave.id)
    db.commit()
    return _leave_out(leave, user.name, now())


@router.get("/requests")
def list_leave_requests(
    kind: Literal["home_leave", "outing"] | None = None,
    status: Literal["pending", "approved", "rejected", "cancelled", "out", "returned", "overdue"]
    | None = None,
    outing_window_id: uuid.UUID | None = None,
    q: str = Query("", max_length=100),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    stamp = now()
    query = (
        select(LeaveRequest, User.name.label("student_name"), Student.parent_phone)
        .join(Student, Student.user_id == LeaveRequest.student_id)
        .where(scope(user, db).predicate(Student))
        .join(User, User.id == LeaveRequest.student_id)
        .where(scope(user, db).predicate(LeaveRequest))
    )
    if kind:
        query = query.where(LeaveRequest.kind == kind)
    if outing_window_id:
        query = query.where(LeaveRequest.outing_window_id == outing_window_id)
    if status == "overdue":
        query = query.where(LeaveRequest.status == "out", LeaveRequest.expected_return_at < stamp)
    elif status:
        query = query.where(LeaveRequest.status == status)
    if term := q.strip():
        query = query.where(
            or_(
                LeaveRequest.hostel_member_id.icontains(term, autoescape=True),
                LeaveRequest.roll_number.icontains(term, autoescape=True),
                LeaveRequest.pass_code.icontains(term, autoescape=True),
                User.name.icontains(term, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(
        query.order_by(LeaveRequest.created_at.desc(), LeaveRequest.id).limit(limit).offset(offset)
    )
    return {
        "total": total,
        "items": [
            dict(_leave_out(r, name, stamp), parent_phone=phone if r.status == "pending" else None)
            for r, name, phone in rows
        ],
    }


@router.post("/requests/{req_id}/parent-verify")
def verify_parent(
    req_id: uuid.UUID,
    body: ParentVerifyIn,
    request: Request,
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    leave = db.scalar(select(LeaveRequest).where(LeaveRequest.id == req_id).with_for_update())
    if not leave:
        raise err(404, "NOT_FOUND", "Leave request not found.")
    scope(user, db).check(leave.hostel_id, leave.block)
    if leave.revision != body.expected_revision:
        raise err(409, "STALE_REQUEST", "Request changed. Refresh and try again.")
    if leave.status != "pending":
        raise err(409, "ALREADY_DECIDED", "Parent verification applies only to pending requests.")
    if body.verified:
        eligible(db, leave, now())
    leave.parent_verified = body.verified
    leave.parent_verified_by = user.id
    leave.parent_verified_at = now()
    leave.revision += 1
    _log_event(
        db, leave.id, "parent_verified_yes" if body.verified else "parent_verified_no", user, body.note
    )
    audit(
        db,
        request,
        user,
        "leave.parent_verified",
        "leave_request",
        leave.id,
        after={"verified": body.verified, "note": body.note},
    )
    db.commit()
    student_user = db.get(User, leave.student_id)
    return _leave_out(leave, student_user.name if student_user else None, now())


@router.post("/requests/{req_id}/decision")
def decide_leave(
    req_id: uuid.UUID,
    body: LeaveDecisionIn,
    request: Request,
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    leave = db.scalar(select(LeaveRequest).where(LeaveRequest.id == req_id).with_for_update())
    if not leave:
        raise err(404, "NOT_FOUND", "Leave request not found.")
    scope(user, db).check(leave.hostel_id, leave.block)
    if leave.revision != body.expected_revision:
        raise err(409, "STALE_REQUEST", "Request changed. Refresh and try again.")
    if leave.status != "pending":
        raise err(409, "ALREADY_DECIDED", "This request has already been decided.")

    stamp = now()
    if body.approve:
        if leave.parent_verified is not True:
            raise err(
                409,
                "PARENT_VERIFICATION_REQUIRED",
                "Parent call verification is required before approving home leave or outing.",
            )
        eligible(db, leave, stamp)
        token = _qr_token(leave.id, leave.pass_code)
        leave.pass_hash = _hash_token(token)
        leave.status = "approved"
    else:
        leave.status = "rejected"
        leave.pass_hash = None

    leave.decided_by = user.id
    leave.decided_at = stamp
    leave.decision_note = body.note
    leave.revision += 1
    _log_event(db, leave.id, leave.status, user, body.note)
    audit(
        db,
        request,
        user,
        f"leave.{leave.status}",
        "leave_request",
        leave.id,
        after={"hostel_member_id": leave.hostel_member_id, "pass_code": leave.pass_code, "note": body.note},
    )
    db.commit()
    student_user = db.get(User, leave.student_id)
    return _leave_out(leave, student_user.name if student_user else None, stamp)
