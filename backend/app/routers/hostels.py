import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import coverage_policy, housing
from ..db import get_db
from ..deps import allowed_hostel_ids, audit, err, require_roles, scope
from ..housing import active, label
from ..models import (
    STAFF_ROLES,
    Allocation,
    Block,
    Coverage,
    Device,
    Floor,
    Hostel,
    Room,
    Student,
    User,
    now,
)
from ..schemas import BlockIn, BlockPatch, HostelIn, HostelOut, HostelPatch
from .coverage import cancel_related

router = APIRouter(prefix="/hostels", tags=["hostels"])


@router.get("/dashboard")
def hostel_dashboard(user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)):
    """Scoped live housing, category and temporary coverage summary for any staff role."""
    s = scope(user, db)
    visible = s.visible()
    hostels = select(Hostel.id).where(Hostel.active)
    if visible is not None:
        hostels = hostels.where(Hostel.id.in_(visible))
    allowed = list(db.scalars(hostels.order_by(Hostel.id).with_for_update(read=True)))
    blocks_q = select(func.count(Block.id)).where(
        Block.active, Block.hostel_id.in_(allowed), s.predicate(Block)
    )
    blocks_count = db.scalar(blocks_q) or 0

    rooms_enabled = housing.installed(db)
    rooms_count = 0
    capacity_total = 0
    occupied_beds = 0
    unassigned_students = 0
    if rooms_enabled:
        rooms_count = (
            db.scalar(select(func.count(Room.id)).where(Room.hostel_id.in_(allowed), s.predicate(Room))) or 0
        )
        capacity_total = (
            db.scalar(select(func.sum(Room.capacity)).where(Room.hostel_id.in_(allowed), s.predicate(Room)))
            or 0
        )
        occupied_beds = (
            db.scalar(
                select(func.count(Allocation.student_id))
                .join(Room, Room.id == Allocation.room_id)
                .where(Room.hostel_id.in_(allowed), s.predicate(Room))
            )
            or 0
        )
        has_bed = select(Allocation.student_id).where(Allocation.student_id == Student.user_id).exists()
        unassigned_students = (
            db.scalar(
                select(func.count(Student.user_id)).where(
                    Student.left_on.is_(None),
                    Student.hostel_id.in_(allowed),
                    s.predicate(Student),
                    ~has_bed,
                )
            )
            or 0
        )

    categories: dict[str, dict[str, int]] = {}
    for cat in ("boys", "girls"):
        hq = select(Hostel.id).where(Hostel.active, Hostel.category == cat)
        hq = hq.where(Hostel.id.in_(allowed))
        hostel_count = db.scalar(select(func.count()).select_from(hq.subquery())) or 0
        student_count = (
            db.scalar(
                select(func.count(Student.user_id))
                .join(Hostel, Hostel.id == Student.hostel_id)
                .where(
                    Hostel.active,
                    Hostel.category == cat,
                    Student.left_on.is_(None),
                    Student.hostel_id.in_(allowed),
                    s.predicate(Student),
                )
            )
            or 0
        )
        cap = (
            db.scalar(
                select(func.sum(Room.capacity))
                .join(Hostel, Hostel.id == Room.hostel_id)
                .where(Hostel.active, Hostel.category == cat, s.predicate(Room))
            )
            or 0
            if rooms_enabled
            else 0
        )
        occ = (
            db.scalar(
                select(func.count(Allocation.student_id))
                .join(Room, Room.id == Allocation.room_id)
                .join(Hostel, Hostel.id == Room.hostel_id)
                .where(Hostel.active, Hostel.category == cat, s.predicate(Room))
            )
            or 0
            if rooms_enabled
            else 0
        )
        if hostel_count > 0:
            categories[cat] = {
                "hostels": hostel_count,
                "students": student_count,
                "capacity": cap,
                "occupied": occ,
            }

    stamp = now()
    active_covers = []
    if user.role == "warden":
        rows = db.execute(
            select(Coverage.id, Hostel.name.label("hostel_name"), Coverage.block, Coverage.ends_at)
            .join(Hostel, Hostel.id == Coverage.hostel_id)
            .where(
                Coverage.warden_id == user.id,
                coverage_policy.active_at(stamp),
            )
            .order_by(Coverage.ends_at)
        ).mappings()
        active_covers = [dict(r) for r in rows]

    return {
        "blocks_count": blocks_count,
        "rooms_count": rooms_count,
        "capacity_total": capacity_total,
        "occupied_beds": occupied_beds,
        "unassigned_students": unassigned_students,
        "by_category": categories,
        "active_coverage": active_covers,
    }


@router.get("", response_model=list[HostelOut])
def list_hostels(user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)):
    q = (
        select(Hostel, func.count(Student.user_id), func.count(Device.id))
        .outerjoin(
            Student,
            and_(
                Student.hostel_id == Hostel.id, Student.left_on.is_(None), scope(user, db).predicate(Student)
            ),
        )
        .outerjoin(Device, and_(Device.student_id == Student.user_id, Device.status == "active"))
        .group_by(Hostel.id)
        .order_by(Hostel.name)
    )
    allowed = allowed_hostel_ids(user, db)
    if allowed is not None:
        q = q.where(Hostel.id.in_(allowed))
    return [
        HostelOut.model_validate(h).model_copy(
            update={"students": count, "linked": linked, "whole_hostel": scope(user, db).full(h.id)}
        )
        for h, count, linked in db.execute(q)
    ]


@router.post("", response_model=HostelOut, status_code=201)
def create_hostel(
    body: HostelIn,
    request: Request,
    user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    hostel = Hostel(**body.model_dump())
    db.add(hostel)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise err(409, "HOSTEL_EXISTS", "A hostel with this code or name already exists.") from None
    audit(
        db,
        request,
        user,
        "hostel.created",
        "hostel",
        hostel.id,
        after=body.model_dump(),
    )
    db.commit()
    return hostel


@router.patch("/{hostel_id}", response_model=HostelOut)
def update_hostel(
    hostel_id: uuid.UUID,
    body: HostelPatch,
    request: Request,
    user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    hostel = db.get(Hostel, hostel_id, with_for_update=True)
    if hostel is None:
        raise err(404, "NOT_FOUND", "Hostel not found.")
    before = {"name": hostel.name, "active": hostel.active, "category": hostel.category}
    changes = body.model_dump(exclude_unset=True)
    if body.active is False or ("category" in changes and changes["category"] != hostel.category):
        cancel_related(
            db, request, user, Coverage.hostel_id == hostel_id, "Hostel deactivated or category changed"
        )
    if hostel.category and changes.get("category", hostel.category) != hostel.category:
        if db.scalar(
            select(Student.user_id).where(Student.hostel_id == hostel_id, Student.left_on.is_(None)).limit(1)
        ):
            raise err(409, "HAS_RESIDENTS", "Move current residents before changing the hostel category.")
    for key, value in changes.items():
        setattr(hostel, key, value)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise err(409, "HOSTEL_EXISTS", "A hostel with this name already exists.") from None
    audit(db, request, user, "hostel.updated", "hostel", hostel.id, before=before, after=changes)
    db.commit()
    return hostel


def block_details(block):
    return {
        "id": str(block.id),
        "hostel_id": str(block.hostel_id),
        "code": block.code,
        "name": block.name,
        "active": block.active,
        "revision": block.revision,
    }


@router.get("/{hostel_id}/blocks")
def blocks(
    hostel_id: uuid.UUID, user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)
):
    allowed = allowed_hostel_ids(user, db)
    if allowed is not None and hostel_id not in allowed:
        raise err(403, "FORBIDDEN_HOSTEL", "This hostel is not assigned to you.")
    if db.get(Hostel, hostel_id) is None:
        raise err(404, "NOT_FOUND", "Hostel not found.")
    rows = db.execute(
        select(Block, func.count(Room.id))
        .outerjoin(Room, and_(Room.hostel_id == Block.hostel_id, Room.block == Block.code))
        .where(Block.hostel_id == hostel_id, scope(user, db).predicate(Block))
        .group_by(Block.id)
        .order_by(Block.name)
    )
    return [{**block_details(block), "rooms": count} for block, count in rows]


def save_block(db, request, user, block, before=None):
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise err(409, "BLOCK_EXISTS", "This hostel already has a block with that name or code.") from None
    data = block_details(block)
    audit(
        db,
        request,
        user,
        "block.updated" if before else "block.created",
        "block",
        block.id,
        before=before,
        after=data,
    )
    db.commit()
    return data


@router.post("/{hostel_id}/blocks", status_code=201)
def add_block(
    hostel_id: uuid.UUID,
    body: BlockIn,
    request: Request,
    user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    active(db, hostel_id)
    block = Block(hostel_id=hostel_id, **body.model_dump())
    db.add(block)
    return save_block(db, request, user, block)


@router.patch("/{hostel_id}/blocks/{block_id}")
def update_block(
    hostel_id: uuid.UUID,
    block_id: uuid.UUID,
    body: BlockPatch,
    request: Request,
    user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    active(db, hostel_id)
    block = db.get(Block, block_id)
    if not block or block.hostel_id != hostel_id:
        raise err(404, "NOT_FOUND", "Block not found.")
    if body.revision != block.revision:
        raise err(409, "STALE", "Block changed. Refresh before editing.")
    if body.active is False:
        if db.scalar(
            select(Floor.id)
            .where(Floor.hostel_id == hostel_id, Floor.block == block.code, Floor.active)
            .limit(1)
        ):
            raise err(409, "HAS_FLOORS", "Deactivate all floors before deactivating this block.")
        if db.scalar(select(Room.id).where(Room.hostel_id == hostel_id, Room.block == block.code).limit(1)):
            raise err(409, "HAS_ROOMS", "Move all rooms before deactivating this block.")
        residents = db.scalars(
            select(Student.block).where(Student.hostel_id == hostel_id, Student.left_on.is_(None))
        )
        if any(label(code) == block.code for code in residents):
            raise err(409, "HAS_RESIDENTS", "Reassign residents before deactivating this block.")
    before = block_details(block)
    if body.active is False:
        cancel_related(
            db,
            request,
            user,
            and_(Coverage.hostel_id == hostel_id, Coverage.block == block.code),
            "Block deactivated",
        )
    for key, value in body.model_dump(exclude_unset=True, exclude={"revision"}).items():
        setattr(block, key, value)
    block.revision += 1
    return save_block(db, request, user, block, before)
