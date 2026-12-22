from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, insert, literal, select
from sqlalchemy.orm import Session

from .. import push
from ..db import get_db
from ..deps import audit, err, require_roles, scope
from ..models import STAFF_ROLES, Allocation, Block, Hostel, RollCall, RollMember, Room, Student, User, now

router = APIRouter(prefix="/roll-calls", tags=["roll calls"])
IST = timezone(timedelta(hours=5, minutes=30))
TIME = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"
writer = require_roles("super_admin", "warden")


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    block_id: UUID
    day: date
    start: str = Field(pattern=TIME)
    minutes: int = Field(ge=1, le=1440)


def window(day, start, minutes):
    if not 2000 <= day.year <= 9998:
        raise err(422, "INVALID_WINDOW", "Choose a date supported by the attendance calendar.")
    begins = datetime.fromisoformat(f"{day.isoformat()}T{start}").replace(tzinfo=IST)
    try:
        return begins, begins + timedelta(minutes=minutes)
    except OverflowError:
        raise err(422, "INVALID_WINDOW", "Choose an earlier date.") from None


def residents_query():
    return (
        select(
            Student.user_id,
            Student.hostel_id,
            Student.block,
            Room.id.label("verified_room"),
            Allocation.assignment_id,
            Room.number,
            Allocation.bed,
        )
        .join(User, User.id == Student.user_id)
        .outerjoin(Allocation, Allocation.student_id == Student.user_id)
        .outerjoin(
            Room,
            and_(
                Room.id == Allocation.room_id,
                Room.hostel_id == Student.hostel_id,
                Room.block == Student.block,
            ),
        )
        .where(Student.left_on.is_(None), User.status == "active")
        .subquery()
    )


@router.get("/preview")
def preview(
    block_id: UUID,
    day: date,
    start: str = Query(pattern=TIME),
    minutes: int = Query(ge=1, le=1440),
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    starts_at, ends_at = window(day, start, minutes)

    # Count residents by their current block. A provisional room label is
    # insufficient evidence of a confirmed bed in that block.
    residents = residents_query()
    row = db.execute(
        select(
            Block.name,
            func.count(residents.c.user_id).label("residents"),
            func.count(residents.c.verified_room).label("allocated"),
        )
        .join(Hostel, Hostel.id == Block.hostel_id)
        .outerjoin(residents, and_(residents.c.hostel_id == Block.hostel_id, residents.c.block == Block.code))
        .where(Block.id == block_id, Block.active, Hostel.active, scope(user, db).predicate(Block))
        .group_by(Block.id)
    ).one_or_none()
    if row is None:
        raise err(404, "BLOCK_UNAVAILABLE", "Choose an active block in your assignment.")
    return {
        "block": row.name,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "residents": row.residents,
        "confirmed_beds": row.allocated,
        "awaiting_placement": row.residents - row.allocated,
    }


def assigned_block(db, user, block_id, lock=False):
    query = (
        select(Block)
        .join(Hostel)
        .where(Block.id == block_id, Block.active, Hostel.active, scope(user, db).predicate(Block))
    )
    # Serialize every schedule and lifecycle change on this block, including the
    # first window where there is no existing roll-call row to lock.
    if lock:
        query = query.with_for_update(of=Block)
    block = db.scalar(query)
    if not block:
        raise err(404, "BLOCK_UNAVAILABLE", "Choose an active block in your assignment.")
    return block


def status(call, stamp):
    if call.cancelled_at:
        return "cancelled"
    if call.closed_at or stamp >= call.ends_at:
        return "closed" if call.opened_at else "expired"
    if call.opened_at:
        return "open"
    return "ready" if stamp >= call.starts_at else "scheduled"


@router.get("")
def calls(block_id: UUID, user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)):
    assigned_block(db, user, block_id)
    rows = db.execute(
        select(RollCall, func.count(RollMember.student_id), func.count(RollMember.room))
        .outerjoin(RollMember)
        .where(RollCall.block_id == block_id)
        .group_by(RollCall.id)
        .order_by(RollCall.starts_at.desc())
    ).all()
    stamp = now()
    return [
        {
            "id": call.id,
            "starts_at": call.starts_at,
            "ends_at": call.ends_at,
            "status": status(call, stamp),
            "opened_at": call.opened_at,
            "closed_at": call.closed_at,
            "residents": total,
            "confirmed_beds": confirmed,
        }
        for call, total, confirmed in rows
    ]


@router.post("", status_code=201)
def schedule(body: Schedule, request: Request, user: User = Depends(writer), db: Session = Depends(get_db)):
    start, end = window(body.day, body.start, body.minutes)
    block = assigned_block(db, user, body.block_id, lock=True)
    stamp = now()
    if start < stamp.replace(second=0, microsecond=0):
        raise err(422, "PAST_WINDOW", "Choose the current minute or a future start time.")
    if db.scalar(
        select(RollCall.id).where(
            RollCall.block_id == block.id,
            RollCall.cancelled_at.is_(None),
            RollCall.starts_at < end,
            RollCall.ends_at > start,
        )
    ):
        raise err(409, "OVERLAP", "This block already has a roll call in that window.")
    call = RollCall(block_id=block.id, starts_at=start, ends_at=end, created_by=user.id)
    db.add(call)
    db.flush()
    audit(
        db,
        request,
        user,
        "roll_call.scheduled",
        "roll_call",
        call.id,
        after={"block_id": str(block.id), "starts_at": start.isoformat(), "ends_at": end.isoformat()},
    )
    db.commit()
    return {"id": call.id}


@router.post("/{call_id}/{action}")
def change(
    call_id: UUID,
    action: Literal["open", "close", "cancel"],
    request: Request,
    user: User = Depends(writer),
    db: Session = Depends(get_db),
):
    bid = db.scalar(select(RollCall.block_id).where(RollCall.id == call_id))
    block = assigned_block(db, user, bid, lock=True)
    call = db.get(RollCall, call_id)
    stamp = now()
    previous = status(call, stamp)
    allowed = {"open": {"ready"}, "close": {"open"}, "cancel": {"ready", "scheduled"}}
    if previous not in allowed[action]:
        raise err(409, "INVALID_STATE", "This action is unavailable. Refresh the roll calls.")
    if action == "open":
        residents = residents_query().c
        roster = select(
            literal(call.id), residents.user_id, residents.assignment_id, residents.number, residents.bed
        ).where(residents.hostel_id == block.hostel_id, residents.block == block.code)
        db.execute(
            insert(RollMember).from_select(["call_id", "student_id", "assignment_id", "room", "bed"], roster)
        )
        if not db.scalar(select(RollMember.student_id).where(RollMember.call_id == call.id).limit(1)):
            raise err(409, "EMPTY_ROSTER", "Assign residents before opening this roll call.")
        if now() >= call.ends_at:
            raise err(409, "EXPIRED", "This window has ended.")
        call.opened_at = stamp
        push.queue(db, call.id, "open")
    elif action == "close":
        call.closed_at = stamp
    else:
        call.cancelled_at = stamp
    current = status(call, stamp)
    audit(
        db,
        request,
        user,
        "roll_call." + current,
        "roll_call",
        call.id,
        before={"status": previous},
        after={"status": current},
    )
    db.commit()
    return {"status": current}
