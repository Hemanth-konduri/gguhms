"""L3: Dedicated Gate Security pass verification and atomic OUT/IN register API.

Least privilege:
  - Accessible ONLY to gate_security (and super_admin oversight).
  - Never returns parent contacts, home addresses, destination or reason.
  - Supports signed QR token lookup (verified via SHA-256 + constant-time compare)
    as well as Hostel ID (primary), Pass Code, and Roll Number.
  - Every OUT and IN scan is row-locked, revision-checked, and logged append-only.
"""

import hashlib
import hmac
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, err, require_roles
from ..lifecycle import lock_user, throttle
from ..models import Hostel, LeaveEvent, LeaveRequest, User, now
from .leaves import eligible

router = APIRouter(prefix="/gate", tags=["gate"])
GATE_ROLES = ("gate_security", "super_admin")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GateScanIn(Strict):
    expected_revision: int = Field(ge=1, strict=True)
    qr_token: str | None = Field(default=None, min_length=1, max_length=120)
    checked_id: bool = Field(default=False, strict=True)
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def check_note(cls, v):
        if v is not None and not v.isprintable():
            raise ValueError("Invalid characters")
        return v or None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _verify_qr_if_present(leave: LeaveRequest, token: str | None):
    if token is None:
        return
    if not leave.pass_hash or not hmac.compare_digest(leave.pass_hash, _hash(token)):
        raise err(403, "INVALID_QR_TOKEN", "Invalid or tampered QR gate pass.")


def _gate_view(r: LeaveRequest, student_name: str, hostel_name: str, stamp: datetime) -> dict:
    """Minimal guard-facing projection: NO parent details, destination, or reason."""
    return {
        "id": r.id,
        "pass_code": r.pass_code,
        "kind": r.kind,
        "student_name": student_name,
        "hostel_member_id": r.hostel_member_id,
        "roll_number": r.roll_number,
        "hostel_name": hostel_name,
        "block": r.block,
        "departure_at": r.departure_at,
        "expected_return_at": r.expected_return_at,
        "status": r.status,
        "overdue": r.status == "out" and r.expected_return_at < stamp,
        "checked_out_at": r.checked_out_at,
        "checked_in_at": r.checked_in_at,
        "late_return": r.late_return,
        "revision": r.revision,
    }


def _log_event(
    db: Session, request_id: uuid.UUID, event: str, actor: User, stamp: datetime, note: str | None
):
    db.add(
        LeaveEvent(
            request_id=request_id,
            event=event,
            actor_id=actor.id,
            actor_role=actor.role,
            note=note,
            at=stamp,
        )
    )


class Lookup(Strict):
    q: str = Field(min_length=1, max_length=120)


@router.post("/lookup")
def gate_lookup(
    request: Request,
    body: Lookup,
    user: User = Depends(require_roles(*GATE_ROLES)),
    db: Session = Depends(get_db),
):
    throttle(db, request, "gate-lookup", str(user.id), 120)
    term = body.q
    stamp = now()
    base = (
        select(LeaveRequest, User.name.label("student_name"), Hostel.name.label("hostel_name"))
        .join(User, User.id == LeaveRequest.student_id)
        .join(Hostel, Hostel.id == LeaveRequest.hostel_id)
    )
    base = base.where(LeaveRequest.status.in_(("approved", "out")))
    if "." in term and term.startswith(("HL-", "OT-")):
        # Signed QR token lookup (verified via hashed token)
        digest = _hash(term)
        rows = [
            (r, sn, hn)
            for r, sn, hn in db.execute(base.where(LeaveRequest.pass_hash == digest).limit(2))
            if r.pass_hash and hmac.compare_digest(r.pass_hash, digest)
        ]
    else:
        rows = list(
            db.execute(
                base.where(
                    or_(
                        func.upper(LeaveRequest.hostel_member_id) == term.upper(),
                        func.upper(LeaveRequest.pass_code) == term.upper(),
                        func.upper(LeaveRequest.roll_number) == term.upper(),
                    ),
                )
                .order_by(LeaveRequest.departure_at.desc())
                .limit(10)
            )
        )
    return [_gate_view(r, sn, hn, stamp) for r, sn, hn in rows]


@router.get("/active")
def gate_active(
    _: User = Depends(require_roles(*GATE_ROLES)),
    db: Session = Depends(get_db),
):
    stamp = now()
    base = (
        select(LeaveRequest, User.name.label("student_name"), Hostel.name.label("hostel_name"))
        .join(User, User.id == LeaveRequest.student_id)
        .join(Hostel, Hostel.id == LeaveRequest.hostel_id)
    )
    out_rows = list(
        db.execute(
            base.where(LeaveRequest.status == "out")
            .order_by(LeaveRequest.expected_return_at.asc())
            .limit(200)
        )
    )
    ready_rows = list(
        db.execute(
            base.where(
                LeaveRequest.status == "approved",
                LeaveRequest.departure_at <= stamp,
                LeaveRequest.expected_return_at > stamp,
                User.status == "active",
                Hostel.active,
            )
            .order_by(LeaveRequest.departure_at.asc())
            .limit(200)
        )
    )
    return {
        "as_of": stamp,
        "currently_out": [_gate_view(r, sn, hn, stamp) for r, sn, hn in out_rows],
        "ready_to_depart": [_gate_view(r, sn, hn, stamp) for r, sn, hn in ready_rows],
    }


@router.post("/passes/{req_id}/checkout")
def gate_checkout(
    req_id: uuid.UUID,
    body: GateScanIn,
    request: Request,
    user: User = Depends(require_roles(*GATE_ROLES)),
    db: Session = Depends(get_db),
):
    sid = db.scalar(select(LeaveRequest.student_id).where(LeaveRequest.id == req_id))
    if sid:
        lock_user(db, sid)
    leave = db.scalar(select(LeaveRequest).where(LeaveRequest.id == req_id).with_for_update())
    if not leave:
        raise err(404, "NOT_FOUND", "Gate pass not found.")
    if leave.revision != body.expected_revision:
        raise err(409, "STALE_PASS", "Pass status changed. Re-scan and try again.")
    if leave.status != "approved" or leave.parent_verified is not True:
        raise err(409, "NOT_ELIGIBLE", "Only parent-verified approved passes can check OUT.")
    if body.qr_token is None and not body.checked_id:
        raise err(422, "ID_REQUIRED", "Scan the signed pass or confirm a physical ID check.")
    _verify_qr_if_present(leave, body.qr_token)

    stamp = now()
    eligible(db, leave, stamp)
    if stamp < leave.departure_at:
        raise err(409, "TOO_EARLY", "Departure time has not arrived.")
    if db.scalar(
        select(LeaveRequest.id).where(
            LeaveRequest.student_id == leave.student_id, LeaveRequest.status == "out"
        )
    ):
        raise err(409, "ALREADY_OUT", "Record the previous return first.")
    leave.status = "out"
    leave.checked_out_at = stamp
    leave.checked_out_by = user.id
    leave.revision += 1
    _log_event(db, leave.id, "checked_out", user, stamp, body.note)
    audit(
        db,
        request,
        user,
        "leave.checked_out",
        "leave_request",
        leave.id,
        after={
            "method": "signed" if body.qr_token else "physical_id",
            "pass_code": leave.pass_code,
            "hostel_member_id": leave.hostel_member_id,
        },
    )
    db.commit()
    student_user = db.get(User, leave.student_id)
    hostel = db.get(Hostel, leave.hostel_id)
    return _gate_view(leave, student_user.name, hostel.name, stamp)


@router.post("/passes/{req_id}/checkin")
def gate_checkin(
    req_id: uuid.UUID,
    body: GateScanIn,
    request: Request,
    user: User = Depends(require_roles(*GATE_ROLES)),
    db: Session = Depends(get_db),
):
    leave = db.scalar(select(LeaveRequest).where(LeaveRequest.id == req_id).with_for_update())
    if not leave:
        raise err(404, "NOT_FOUND", "Gate pass not found.")
    if leave.revision != body.expected_revision:
        raise err(409, "STALE_PASS", "Pass status changed. Re-scan and try again.")
    if leave.status != "out":
        raise err(409, "NOT_OUT", "Only departed passes can check IN.")
    if body.qr_token is None and not body.checked_id:
        raise err(422, "ID_REQUIRED", "Scan the signed pass or confirm a physical ID check.")
    _verify_qr_if_present(leave, body.qr_token)

    stamp = now()
    is_late = stamp > leave.expected_return_at
    leave.pass_hash = None
    leave.status = "returned"
    leave.checked_in_at = stamp
    leave.checked_in_by = user.id
    leave.late_return = is_late
    leave.revision += 1
    _log_event(db, leave.id, "checked_in", user, stamp, body.note)
    if is_late:
        _log_event(db, leave.id, "late_return", user, stamp, None)
    audit(
        db,
        request,
        user,
        "leave.checked_in",
        "leave_request",
        leave.id,
        after={
            "pass_code": leave.pass_code,
            "hostel_member_id": leave.hostel_member_id,
            "late_return": is_late,
            "method": "signed" if body.qr_token else "physical_id",
        },
    )
    db.commit()
    student_user = db.get(User, leave.student_id)
    hostel = db.get(Hostel, leave.hostel_id)
    return _gate_view(leave, student_user.name, hostel.name, stamp)
