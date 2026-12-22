import io
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from openpyxl import Workbook
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import allowed_hostel_ids, audit, err, require_roles, scope
from ..housing import active, installed, label, place, position, require_block
from ..lifecycle import invalidate_location, lock_user
from ..models import STAFF_ROLES, Allocation, Block, Floor, Hostel, Room, Student, User
from ..schemas import BuildingPatch, NamedBuilding
from .students import cancel_unused_passes

router = APIRouter(prefix="/rooms", tags=["housing"])
staff = require_roles(*STAFF_ROLES)
admin = require_roles("super_admin")


class Location(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    block: str = Field(min_length=1, max_length=20)
    number: str = Field(min_length=1, max_length=20)

    @field_validator("block", "number", mode="before")
    @classmethod
    def canonical(cls, v):
        if not isinstance(v, str) or not v.isprintable():
            raise ValueError("Invalid label")
        return label(v)


class FloorIn(NamedBuilding):
    block: str = Field(min_length=1, max_length=20)
    level: int = Field(ge=-10, le=200, strict=True)
    name: str = Field(min_length=1, max_length=80)

    @field_validator("block", mode="before")
    @classmethod
    def code(cls, v):
        if not isinstance(v, str) or not v.isprintable():
            raise ValueError("Invalid block")
        return label(v)


class FloorPatch(BuildingPatch):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    revision: int = Field(ge=1, strict=True)


class RoomIn(Location):
    floor: int = Field(ge=-10, le=200, strict=True)
    capacity: int = Field(ge=0, le=500, strict=True)


class EditRoom(RoomIn):
    revision: int = Field(ge=1, strict=True)


class Move(Location):
    expected: uuid.UUID | None
    bed: int = Field(ge=1, le=500, strict=True)


def ensure(db):
    if not installed(db):
        raise err(503, "MIGRATION_PENDING", "Apply database migration 0004 to enable room management.")


def details(room):
    return {
        "id": str(room.id),
        "block": room.block,
        "number": room.number,
        "floor": room.floor,
        "capacity": room.capacity,
        "revision": room.revision,
    }


def floor_details(f):
    return {
        "id": str(f.id),
        "hostel_id": str(f.hostel_id),
        "block": f.block,
        "level": f.level,
        "name": f.name,
        "active": f.active,
        "revision": f.revision,
    }


def save_floor(db, request, user, floor, before=None):
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise err(409, "FLOOR_EXISTS", "That floor number or name is already in use in this block.") from None
    data = floor_details(floor)
    audit(
        db,
        request,
        user,
        "floor.updated" if before else "floor.created",
        "floor",
        floor.id,
        before=before,
        after=data,
    )
    db.commit()
    return data


@router.post("/{hostel_id}/floors", status_code=201)
def create_floor(
    hostel_id: uuid.UUID,
    body: FloorIn,
    request: Request,
    user: User = Depends(admin),
    db: Session = Depends(get_db),
):
    active(db, hostel_id)
    require_block(db, hostel_id, body.block)
    floor = Floor(hostel_id=hostel_id, **body.model_dump())
    db.add(floor)
    return save_floor(db, request, user, floor)


@router.patch("/{hostel_id}/floors/{floor_id}")
def edit_floor(
    hostel_id: uuid.UUID,
    floor_id: uuid.UUID,
    body: FloorPatch,
    request: Request,
    user: User = Depends(admin),
    db: Session = Depends(get_db),
):
    active(db, hostel_id)
    floor = db.get(Floor, floor_id)
    if not floor or floor.hostel_id != hostel_id:
        raise err(404, "NOT_FOUND", "Floor not found.")
    require_block(db, hostel_id, floor.block)
    if floor.revision != body.revision:
        raise err(409, "STALE", "Floor changed. Refresh before editing.")
    if body.active is False and db.scalar(
        select(Room.id)
        .where(
            Room.hostel_id == hostel_id,
            Room.block == floor.block,
            Room.floor == floor.level,
            Room.capacity > 0,
        )
        .limit(1)
    ):
        raise err(409, "OPEN_ROOMS", "Move residents and close or relocate all open rooms first.")
    before = floor_details(floor)
    for key, value in body.model_dump(exclude_unset=True, exclude={"revision"}).items():
        setattr(floor, key, value)
    floor.revision += 1
    return save_floor(db, request, user, floor, before)


def require_floor(db, hid, body):
    require_block(db, hid, body.block)
    if not db.scalar(
        select(Floor.id).where(
            Floor.hostel_id == hid, Floor.block == body.block, Floor.level == body.floor, Floor.active
        )
    ):
        raise err(409, "UNKNOWN_FLOOR", "Choose an active floor in the selected block.")


def snapshot(db, user, hid=None):
    access = scope(user, db)
    allowed = allowed_hostel_ids(user, db)
    # Housing writers lock hostel rows in the same order. Read related counts
    # under shared locks so a concurrent transfer cannot split a report.
    q = select(Hostel).order_by(Hostel.id).with_for_update(read=True)
    if hid:
        if allowed is not None and hid not in allowed:
            raise err(403, "FORBIDDEN_HOSTEL", "This hostel is not assigned to you.")
        q = q.where(Hostel.id == hid)
    if allowed is not None:
        q = q.where(Hostel.id.in_(allowed))
    hostels = {
        h.id: {
            "id": h.id,
            "name": h.name,
            "code": h.code,
            "active": h.active,
            "capacity": 0,
            "occupied": 0,
            "residents": 0,
            "rooms": [],
            "blocks": [],
            "floors": [],
        }
        for h in db.scalars(q)
    }
    if hid and not hostels:
        raise err(404, "HOSTEL_UNKNOWN", "Hostel not found.")
    if not hostels:
        return []
    for key, count in db.execute(
        select(Student.hostel_id, func.count())
        .where(Student.left_on.is_(None), Student.hostel_id.in_(hostels), access.predicate(Student))
        .group_by(Student.hostel_id)
    ):
        hostels[key]["residents"] = count
    blocks = {}
    floors = {}
    for b in db.scalars(
        select(Block).where(Block.hostel_id.in_(hostels), access.predicate(Block)).order_by(Block.name)
    ):
        row = {"code": b.code, "name": b.name, "active": b.active, "rooms": 0, "capacity": 0, "occupied": 0}
        blocks[b.hostel_id, b.code] = row
        hostels[b.hostel_id]["blocks"].append(row)
    for f in db.scalars(
        select(Floor)
        .where(Floor.hostel_id.in_(hostels), access.predicate(Floor))
        .order_by(Floor.block, Floor.level)
    ):
        row = {**floor_details(f), "rooms": 0, "capacity": 0, "occupied": 0}
        floors[f.hostel_id, f.block, f.level] = row
        hostels[f.hostel_id]["floors"].append(row)
    rooms = {}
    for r, a in db.execute(
        select(Room, Allocation)
        .outerjoin(Allocation, Allocation.room_id == Room.id)
        .where(Room.hostel_id.in_(hostels), access.predicate(Room))
        .order_by(Room.block, Room.floor, Room.number, Allocation.bed)
    ):
        h = hostels[r.hostel_id]
        parents = (blocks[r.hostel_id, r.block], floors[r.hostel_id, r.block, r.floor])
        if r.id not in rooms:
            rooms[r.id] = {**details(r), "beds": []}
            h["rooms"].append(rooms[r.id])
            h["capacity"] += r.capacity
            for parent in parents:
                parent["rooms"] += 1
                parent["capacity"] += r.capacity
        if a:
            h["occupied"] += 1
            for parent in parents:
                parent["occupied"] += 1
            rooms[r.id]["beds"].append(a.bed)
    return sorted(hostels.values(), key=lambda h: (h["name"], str(h["id"])))


@router.get("")
def report(hostel_id: uuid.UUID | None = None, user: User = Depends(staff), db: Session = Depends(get_db)):
    ensure(db)
    return snapshot(db, user, hostel_id)


@router.get("/export.xlsx")
def export(hostel_id: uuid.UUID | None = None, user: User = Depends(staff), db: Session = Depends(get_db)):
    ensure(db)
    wb = Workbook()
    summary = wb.active
    summary.title = "Hostels"
    summary.append(
        [
            "Hostel",
            "Status",
            "Rooms",
            "Beds",
            "Assigned",
            "Free beds",
            "Residents",
            "Unassigned",
            "Occupancy %",
        ]
    )
    rooms = wb.create_sheet("Rooms")
    blocks = wb.create_sheet("Blocks")
    floors = wb.create_sheet("Floors")
    counts = ["Status", "Rooms", "Beds", "Assigned", "Free beds", "Occupancy %"]
    blocks.append(["Hostel", "Block", "Name", *counts])
    floors.append(["Hostel", "Block", "Level", "Floor", *counts])
    rooms.append(["Hostel", "Block", "Floor", "Room", "Beds", "Assigned", "Free beds", "Status"])
    for h in snapshot(db, user, hostel_id):
        n = h["occupied"]
        c = h["capacity"]
        summary.append(
            [
                h["name"],
                "Active" if h["active"] else "Inactive",
                len(h["rooms"]),
                c,
                n,
                c - n,
                h["residents"],
                h["residents"] - n,
                round(100 * n / c, 1) if c else None,
            ]
        )
        for group, sheet in (("blocks", blocks), ("floors", floors)):
            for item in h[group]:
                total, used = item["capacity"], item["occupied"]
                path = [item["code"]] if group == "blocks" else [item["block"], item["level"]]
                sheet.append(
                    [
                        h["code"],
                        *path,
                        item["name"],
                        "Active" if item["active"] else "Inactive",
                        item["rooms"],
                        total,
                        used,
                        total - used,
                        round(100 * used / total, 1) if total else None,
                    ]
                )
        for r in h["rooms"]:
            taken = len(r["beds"])
            size = r["capacity"]
            status = "Closed" if not size else "Full" if size == taken else "Partial" if taken else "Vacant"
            rooms.append([h["code"], r["block"], r["floor"], r["number"], size, taken, size - taken, status])
    for sheet in wb:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = 32 if col[0].column == 1 else 17
            for cell in col:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(
        buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=occupancy.xlsx"},
    )


@router.post("/{hostel_id}", status_code=201)
def create(
    hostel_id: uuid.UUID,
    body: RoomIn,
    request: Request,
    user: User = Depends(admin),
    db: Session = Depends(get_db),
):
    ensure(db)
    active(db, hostel_id)
    require_floor(db, hostel_id, body)
    if not body.capacity:
        raise err(400, "NO_BEDS", "A new room needs at least one bed.")
    if db.scalar(
        select(Room.id).where(
            Room.hostel_id == hostel_id, Room.block == body.block, Room.number == body.number
        )
    ):
        raise err(409, "ROOM_EXISTS", "Room number already exists in this block.")
    r = Room(hostel_id=hostel_id, **body.model_dump())
    db.add(r)
    db.flush()
    audit(db, request, user, "room.created", "room", r.id, after={**details(r), "hostel_id": str(hostel_id)})
    db.commit()
    return details(r)


@router.patch("/{hostel_id}/{room_id}")
def edit(
    hostel_id: uuid.UUID,
    room_id: uuid.UUID,
    body: EditRoom,
    request: Request,
    user: User = Depends(admin),
    db: Session = Depends(get_db),
):
    ensure(db)
    active(db, hostel_id)
    r = db.get(Room, room_id)
    if not r or r.hostel_id != hostel_id:
        raise err(404, "NOT_FOUND", "Room not found.")
    if r.revision != body.revision:
        raise err(409, "STALE", "Room changed. Refresh before editing.")
    before = details(r)
    require_floor(db, hostel_id, body)
    if db.scalar(
        select(Room.id).where(
            Room.hostel_id == hostel_id, Room.block == body.block, Room.number == body.number, Room.id != r.id
        )
    ):
        raise err(409, "ROOM_EXISTS", "Room number already exists in this block.")
    highest = db.scalar(select(func.max(Allocation.bed)).where(Allocation.room_id == room_id))
    if highest and (
        highest > body.capacity or (body.block, body.number, body.floor) != (r.block, r.number, r.floor)
    ):
        raise err(
            409,
            "OCCUPIED",
            "Move affected residents before removing occupied beds or changing the room location.",
        )
    if body.capacity < r.capacity:
        total = db.scalar(select(func.sum(Room.capacity)).where(Room.hostel_id == hostel_id))
        residents = db.scalar(
            select(func.count())
            .select_from(Student)
            .where(Student.hostel_id == hostel_id, Student.left_on.is_(None))
        )
        if total - r.capacity + body.capacity < residents:
            raise err(409, "CAPACITY", "Capacity cannot fall below the current resident count.")
    for k, v in body.model_dump(exclude={"revision"}).items():
        setattr(r, k, v)
    r.revision += 1
    audit(db, request, user, "room.updated", "room", r.id, before=before, after=details(r))
    db.commit()
    return details(r)


@router.post("/{hostel_id}/assign/{student_id}")
def assign(
    hostel_id: uuid.UUID,
    student_id: uuid.UUID,
    body: Move,
    request: Request,
    user: User = Depends(require_roles("super_admin", "warden")),
    db: Session = Depends(get_db),
):
    ensure(db)
    access = scope(user, db)
    access.check(hostel_id, body.block)
    lock_user(db, student_id)
    active(db, hostel_id)
    s = db.get(Student, student_id)
    if not s or s.hostel_id != hostel_id or s.left_on:
        raise err(404, "NOT_FOUND", "Current student not found in this hostel.")
    access.check(hostel_id, s.block)
    current = db.get(Allocation, student_id)
    if body.expected != (current.assignment_id if current else None):
        raise err(409, "STALE", "Assignment changed. Refresh before moving the student.")
    before = position(db, s)
    if s.block != body.block:
        cancel_unused_passes(db, student_id, user)
    s.block, s.room = body.block, body.number
    place(db, s, body.bed, moving=True)
    invalidate_location(db, student_id)
    after = position(db, s)
    audit(
        db,
        request,
        user,
        "bed.moved" if current else "bed.assigned",
        "student",
        student_id,
        before=before,
        after=after,
    )
    db.commit()
    return after
