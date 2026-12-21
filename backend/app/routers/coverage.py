"""Super Admin scheduling and cancellation of additive, time-limited access."""

import uuid
from datetime import timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .. import coverage_policy as policy
from ..db import get_db
from ..deps import audit, err, require_roles
from ..housing import active
from ..lifecycle import lock_user
from ..models import Block, Coverage, CoverageCancellation, Hostel, User, WardenBlock, WardenHostel

router = APIRouter(prefix="/coverage", tags=["coverage"])
admin = require_roles("super_admin")


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=240)

    @field_validator("reason")
    @classmethod
    def printable(cls, v):
        if not v.isprintable():
            raise ValueError("Invalid reason")
        return v


class Grant(Reason):
    warden_id: uuid.UUID
    regular_id: uuid.UUID | None = None
    hostel_id: uuid.UUID
    # Deliberately required. Only an explicit null requests the entire hostel.
    block_id: uuid.UUID | None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime

    @field_validator("starts_at", "ends_at", mode="before")
    @classmethod
    def iso(cls, v):
        if v is not None and (not isinstance(v, str) or "T" not in v):
            raise ValueError("Include a UTC offset")
        return v

    @field_validator("starts_at", "ends_at")
    @classmethod
    def utc(cls, v):
        try:
            return v.astimezone(timezone.utc) if v else None
        except OverflowError as exc:
            raise ValueError("Date outside supported range") from exc


def lock_people(db, actor, *others):
    people = {uid: lock_user(db, uid) for uid in sorted({actor.id, *others} - {None})}
    if actor.status != "active" or actor.role != "super_admin":
        raise err(403, "FORBIDDEN", "Administrator access is no longer active.")
    return people


def description(c):
    return {
        "coverage_id": str(c.id),
        "hostel_id": str(c.hostel_id),
        "block": c.block,
        "regular_id": str(c.regular_id) if c.regular_id else None,
        "starts_at": c.starts_at.isoformat(),
        "ends_at": c.ends_at.isoformat(),
    }


def revoke(db, request, actor, c, reason, stamp):
    # Concurrent automatic and manual cancellation must yield one immutable record.
    saved = db.scalar(
        insert(CoverageCancellation)
        .values(coverage_id=c.id, cancelled_by=actor.id, reason=reason, cancelled_at=stamp)
        .on_conflict_do_nothing()
        .returning(CoverageCancellation.coverage_id)
    )
    if saved:
        audit(db, request, actor, "coverage.cancelled", "user", c.warden_id, after=description(c))
    return bool(saved)


def cancel_related(db, request, actor, condition, reason):
    stamp = policy.now()
    for c in db.scalars(select(Coverage).where(condition, policy.pending_at(stamp)).order_by(Coverage.id)):
        revoke(db, request, actor, c, reason, stamp)


def permanent(db, uid, hid, block):
    if db.get(WardenHostel, (uid, hid)):
        return True
    return bool(block and db.get(WardenBlock, (uid, block.id)))


@router.post("", status_code=201)
def grant(body: Grant, request: Request, actor: User = Depends(admin), db: Session = Depends(get_db)):
    people = lock_people(db, actor, body.warden_id, body.regular_id)
    for uid in (body.warden_id, body.regular_id):
        if uid and (not people[uid] or people[uid].role != "warden" or people[uid].status != "active"):
            raise err(400, "WARDEN_REQUIRED", "Choose active wardens only.")
    hid = body.hostel_id
    active(db, hid)
    block = db.get(Block, body.block_id) if body.block_id else None
    if body.block_id and (not block or not block.active or block.hostel_id != hid):
        raise err(400, "INVALID_BLOCK", "Choose an active block in this hostel.")
    if body.regular_id and (
        body.regular_id == body.warden_id or not permanent(db, body.regular_id, hid, block)
    ):
        raise err(400, "INVALID_REGULAR", "Select another warden permanently assigned to this area.")
    if permanent(db, body.warden_id, hid, block):
        raise err(409, "ALREADY_ASSIGNED", "This warden already covers that area permanently.")
    stamp = policy.now()
    start = max(stamp, body.starts_at) if body.starts_at else stamp
    end = body.ends_at
    if end <= start:
        raise err(422, "INVALID_PERIOD", "The end must be after the start and in the future.")
    overlap = select(Coverage.id).where(
        Coverage.warden_id == body.warden_id,
        Coverage.hostel_id == hid,
        policy.pending_at(start),
        Coverage.starts_at < end,
    )
    if block:
        overlap = overlap.where(or_(Coverage.block == block.code, Coverage.block.is_(None)))
    if db.scalar(overlap.limit(1)):
        raise err(409, "OVERLAP", "This warden already has overlapping coverage for that area.")
    c = Coverage(
        warden_id=body.warden_id,
        regular_id=body.regular_id,
        hostel_id=hid,
        block=block.code if block else None,
        starts_at=start,
        ends_at=end,
        created_at=stamp,
        created_by=actor.id,
        reason=body.reason,
    )
    db.add(c)
    db.flush()
    audit(db, request, actor, "coverage.created", "user", c.warden_id, after=description(c))
    db.commit()
    return {"id": c.id, "starts_at": start, "ends_at": end}


@router.post("/{coverage_id}/cancel")
def cancel(
    coverage_id: uuid.UUID,
    body: Reason,
    request: Request,
    actor: User = Depends(admin),
    db: Session = Depends(get_db),
):
    c = db.get(Coverage, coverage_id)
    if not c:
        raise err(404, "NOT_FOUND", "Coverage not found.")
    lock_people(db, actor, c.warden_id)
    stamp = policy.now()
    if stamp >= c.ends_at or not revoke(db, request, actor, c, body.reason, stamp):
        raise err(409, "COVERAGE_ENDED", "Coverage has already ended.")
    db.commit()
    return {"cancelled_at": stamp}


@router.get("")
def history(
    status: Literal["all", "active", "scheduled", "expired", "cancelled"] = "all",
    warden_id: uuid.UUID | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    actor: User = Depends(admin),
    db: Session = Depends(get_db),
):
    stamp = policy.now()
    q = (
        select(Coverage, CoverageCancellation, Hostel.name)
        .join(Hostel, Hostel.id == Coverage.hostel_id)
        .outerjoin(CoverageCancellation, CoverageCancellation.coverage_id == Coverage.id)
    )
    if warden_id:
        q = q.where(Coverage.warden_id == warden_id)
    if status == "cancelled":
        q = q.where(CoverageCancellation.coverage_id.is_not(None))
    elif status != "all":
        q = q.where(CoverageCancellation.coverage_id.is_(None))
        if status == "expired":
            q = q.where(Coverage.ends_at <= stamp)
        elif status == "scheduled":
            q = q.where(Coverage.starts_at > stamp)
        else:
            q = q.where(Coverage.starts_at <= stamp, Coverage.ends_at > stamp)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(Coverage.created_at.desc(), Coverage.id).limit(limit).offset(offset)).all()
    items = []
    for c, revoked, hostel in rows:
        state = (
            "cancelled"
            if revoked
            else "expired"
            if stamp >= c.ends_at
            else "scheduled"
            if c.starts_at > stamp
            else "active"
        )
        items.append(
            {
                **description(c),
                "hostel": hostel,
                "warden_id": c.warden_id,
                "reason": c.reason,
                "created_at": c.created_at,
                "created_by": c.created_by,
                "status": state,
                "cancelled_by": revoked.cancelled_by if revoked else None,
                "cancelled_at": revoked.cancelled_at if revoked else None,
                "cancel_reason": revoked.reason if revoked else None,
            }
        )
    return {"items": items, "total": total, "as_of": stamp}
