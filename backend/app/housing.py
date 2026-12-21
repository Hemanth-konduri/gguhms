"""Serialize inventory changes and admissions on hostel rows, in UUID order."""

from sqlalchemy import func, select

from .deps import err
from .models import Allocation, Block, Floor, Hostel, Room, Student, new_id


def lock_hostels(db, *ids):
    rows = db.scalars(
        select(Hostel)
        .where(Hostel.id.in_(ids))
        .order_by(Hostel.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {h.id: h for h in rows}


def active(db, hid):
    hostel = lock_hostels(db, hid).get(hid)
    if not hostel or not hostel.active:
        raise err(409, "INACTIVE_HOSTEL", "Choose an active hostel.")
    return hostel


def installed(db):
    # A running revision 0003 API can still read the old roster during rollout.
    if "housing" not in db.info:
        ready = db.scalar(select(func.to_regclass("public.bed_allocations"))) is not None
        if not ready and db.scalar(select(func.to_regclass("public.rooms"))) is not None:
            raise err(503, "SCHEMA_ERROR", "Housing schema unavailable.")
        db.info["housing"] = ready
    return db.info["housing"]


def managed(db, hid):
    if not installed(db):
        return False
    return db.scalar(select(Room.id).where(Room.hostel_id == hid).limit(1)) is not None


def label(value):
    return (value or "").strip().upper()


def require_block(db, hid, code):
    if not db.scalar(select(Block.id).where(Block.hostel_id == hid, Block.code == code, Block.active)):
        raise err(409, "UNKNOWN_BLOCK", "Choose an active block in this hostel.")


def provisional_block(db, hid, value):
    # Retain the pre-inventory admission flow until the first block is registered.
    if value and db.scalar(select(Block.id).where(Block.hostel_id == hid).limit(1)):
        require_block(db, hid, label(value))
        return label(value)
    return value


def verify_assignment(db, student, expected):
    current = db.get(Allocation, student.user_id) if installed(db) else None
    if expected != (current.assignment_id if current else None):
        raise err(409, "STALE", "Bed assignment changed. Refresh the student profile and try again.")


def position(db, student):
    allocation = db.get(Allocation, student.user_id) if installed(db) else None
    return {
        "hostel_id": str(student.hostel_id),
        "block": student.block,
        "room": student.room,
        "bed": allocation.bed if allocation else None,
    }


def release(db, student):
    allocation = db.get(Allocation, student.user_id) if installed(db) else None
    if allocation:
        db.delete(allocation)
        db.flush()


def place(db, student, bed=None, *, moving=False):
    """Call after flushing the student's destination and locking the hostel."""
    hid = student.hostel_id
    active(db, hid)
    if not managed(db, hid):
        student.block = provisional_block(db, hid, student.block)
        if bed is not None or moving:
            raise err(409, "NO_ROOMS", "Create rooms before assigning beds.")
        return None
    if not moving:
        total = db.scalar(select(func.sum(Room.capacity)).where(Room.hostel_id == hid))
        residents = db.scalar(
            select(func.count())
            .select_from(Student)
            .where(Student.hostel_id == hid, Student.left_on.is_(None))
        )
        if residents > total:
            raise err(409, "HOSTEL_FULL", "This hostel has no remaining capacity.")
        unmatched = db.scalar(
            select(Student.user_id)
            .outerjoin(Allocation, Allocation.student_id == Student.user_id)
            .where(
                Student.hostel_id == hid,
                Student.left_on.is_(None),
                Student.user_id != student.user_id,
                Allocation.student_id.is_(None),
            )
            .limit(1)
        )
        if unmatched:
            raise err(409, "RECONCILE", "Assign beds to existing residents before admitting new students.")
    room = db.scalar(
        select(Room).where(
            Room.hostel_id == hid, Room.block == label(student.block), Room.number == label(student.room)
        )
    )
    if not room or not room.capacity:
        raise err(409, "UNKNOWN_ROOM", "Select an open room in this hostel.")
    require_block(db, hid, room.block)
    if not db.scalar(
        select(Floor.id).where(
            Floor.hostel_id == hid, Floor.block == room.block, Floor.level == room.floor, Floor.active
        )
    ):
        raise err(409, "INACTIVE_FLOOR", "Choose a room on an active floor.")
    used = set(
        db.scalars(
            select(Allocation.bed).where(
                Allocation.room_id == room.id, Allocation.student_id != student.user_id
            )
        )
    )
    if bed is None:
        bed = next((n for n in range(1, room.capacity + 1) if n not in used), None)
    if not bed or bed > room.capacity or bed in used:
        raise err(409, "BED_UNAVAILABLE", "That bed or room is full. Refresh and select another bed.")
    old = db.get(Allocation, student.user_id)
    if old and old.room_id == room.id and old.bed == bed:
        raise err(409, "SAME_BED", "Choose a different bed.")
    allocation = old or Allocation(student_id=student.user_id)
    allocation.hostel_id = hid
    allocation.room_id = room.id
    allocation.bed = bed
    allocation.capacity = room.capacity
    allocation.assignment_id = new_id()
    student.block, student.room = room.block, room.number
    db.add(allocation)
    db.flush()
    return bed
