"""Roll-call evidence for supervised checks. Never trust a client verdict."""

from datetime import timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import Field, StrictBool
from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from .. import push
from ..absence import enqueue, on_approved_leave
from ..db import get_db
from ..deps import audit, bearer, err, require_roles
from ..lifecycle import lock_user
from ..models import (
    STAFF_ROLES,
    Allocation,
    AttendanceProof,
    AttendanceRecord,
    AuditLog,
    Block,
    Correction,
    Device,
    Floor,
    Hostel,
    LeaveRequest,
    RefreshToken,
    RollCall,
    RollMember,
    Room,
    Student,
    User,
    now,
)
from ..security import verify_device_signature
from . import location, roll_calls

router = APIRouter(prefix="/attendance", tags=["attendance"])
LIFETIME = timedelta(seconds=90)
REVIEW_TIME = timedelta(minutes=5)


@router.get("/current")
def current(user: User = Depends(location.student), db: Session = Depends(get_db)):
    stamp = now()
    call = db.scalar(
        select(RollCall)
        .join(RollMember)
        .join(Block, Block.id == RollCall.block_id)
        .join(Hostel, Hostel.id == Block.hostel_id)
        .where(
            RollMember.student_id == user.id,
            Block.active,
            Hostel.active,
            Block.hostel_id == user.student.hostel_id,
            Block.code == user.student.block,
            RollCall.opened_at <= stamp,
            RollCall.closed_at.is_(None),
            RollCall.ends_at > stamp,
        )
    )
    if not call:
        return {"status": "unavailable"}
    record = db.get(AttendanceRecord, (call.id, user.id))
    if record:
        return {
            "status": "verified",
            "attendance": record.status,
            "call_id": call.id,
            "ends_at": call.ends_at,
        }
    check_placement(db, call, user.id)
    proof = db.get(AttendanceProof, (call.id, user.id))
    state = "ready"
    if proof and proof.verified_at:
        state = "verified"
    elif (
        proof
        and proof.location_ok
        and proof.session_id == db.info["auth_session"]
        and stamp < proof.consumed_at + REVIEW_TIME
        and (rule := location.latest(db, user.student.hostel_id, call.block_id))
        and rule.enabled
        and rule.version == proof.version
    ):
        state = "awaiting_identity"
    return {"status": state, "call_id": call.id, "ends_at": call.ends_at}


def open_call(db, call_id, block_id):
    # A shared row lock allows parallel students while serializing against early close.
    call = db.scalar(
        select(RollCall)
        .where(RollCall.id == call_id, RollCall.block_id == block_id)
        .with_for_update(read=True)
    )
    if not call or roll_calls.status(call, now()) != "open" or now() < call.opened_at:
        raise err(409, "CALL_CLOSED", "This roll call is unavailable.")
    return call


def check_placement(db, call, student_id):
    member = db.get(RollMember, (call.id, student_id))
    placement = db.get(Allocation, student_id, with_for_update={"read": True})
    if not member or not placement or not member.room or member.assignment_id != placement.assignment_id:
        raise err(409, "PLACEMENT_CHANGED", "Ask your warden to check your roll-call placement.")


def student_context(db, request, user, creds, call_id, action):
    _, block_id, rule, device = location.context(db, request, user, creds, action)
    call = open_call(db, call_id, block_id)
    check_placement(db, call, user.id)
    proof = db.get(AttendanceProof, (call.id, user.id))
    if db.get(AttendanceRecord, (call.id, user.id)) or (proof and proof.verified_at):
        raise err(409, "ALREADY_VERIFIED", "Your check is already complete.")
    return call, rule, device, proof


@router.post("/{call_id}/challenge")
def challenge(
    call_id: UUID,
    request: Request,
    user: User = Depends(location.student),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    call, rule, device, proof = student_context(db, request, user, creds, call_id, "attendance-start")
    stamp = now()
    if stamp >= call.ends_at:
        raise err(409, "CALL_CLOSED", "The roll call has ended.")
    if proof is None:
        proof = AttendanceProof(call_id=call.id, student_id=user.id)
        db.add(proof)
    proof.nonce = uuid4()
    proof.session_id = db.info["auth_session"]
    proof.device_id = device.id
    proof.version = rule.version
    proof.issued_at = stamp
    proof.consumed_at = None
    proof.location_ok = False
    db.commit()
    return {"nonce": proof.nonce, "expires_at": min(stamp + LIFETIME, call.ends_at)}


@router.post("/{call_id}/verify")
def verify(
    call_id: UUID,
    fix: location.Fix,
    request: Request,
    user: User = Depends(location.student),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    call, rule, device, proof = student_context(db, request, user, creds, call_id, "attendance-check")
    if (
        not proof
        or proof.consumed_at
        or proof.nonce != fix.nonce
        or proof.session_id != db.info["auth_session"]
        or proof.device_id != device.id
        or proof.version != rule.version
        or not timedelta() <= now() - proof.issued_at < LIFETIME
    ):
        raise err(409, "CHECK_EXPIRED", "Start a fresh roll-call check.")
    message = fix.message(f"attendance-v1|{call.id}")
    if not verify_device_signature(device.key_alg, device.public_key, message, fix.signature):
        raise err(403, "INVALID_PROOF", "Use your linked phone.")
    result, reason = location.evaluate(db, rule, fix, now(), proof.issued_at)
    stamp = now()
    if stamp >= min(call.ends_at, proof.issued_at + LIFETIME):
        raise err(409, "CHECK_EXPIRED", "Start a fresh roll-call check.")
    proof.consumed_at = stamp
    proof.location_ok = result == "pass"
    audit(
        db,
        request,
        user,
        "attendance.location",
        "roll_call",
        call.id,
        after={"reason": reason, "version": rule.version},
    )
    db.commit()
    return {
        "reason": reason,
        "result": "awaiting_identity" if proof.location_ok else result,
        "attendance_marked": False,
    }


@router.get("/{call_id}/pending")
def pending(call_id: UUID, user: User = Depends(roll_calls.writer), db: Session = Depends(get_db)):
    return _pending(call_id, user, db)


def _pending(call_id, user, db, ids=None):
    bid = db.scalar(select(RollCall.block_id).where(RollCall.id == call_id))
    block = roll_calls.assigned_block(db, user, bid)
    open_call(db, call_id, block.id)
    rule = location.latest(db, block.hostel_id, block.id)
    if not rule or not rule.enabled:
        return []
    rows = db.execute(
        select(AttendanceProof.nonce, User.name, Student.roll_number)
        .join(User, User.id == AttendanceProof.student_id)
        .join(Student, Student.user_id == User.id)
        .join(Device, Device.id == AttendanceProof.device_id)
        .join(RefreshToken, RefreshToken.id == AttendanceProof.session_id)
        .join(
            RollMember,
            and_(
                RollMember.call_id == AttendanceProof.call_id,
                RollMember.student_id == AttendanceProof.student_id,
            ),
        )
        .join(Allocation, Allocation.student_id == Student.user_id)
        .where(
            ~select(AttendanceRecord.student_id)
            .where(AttendanceRecord.call_id == call_id, AttendanceRecord.student_id == Student.user_id)
            .exists(),
            AttendanceProof.student_id.in_(ids) if ids is not None else True,
            Device.status == "active",
            Device.student_id == Student.user_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now(),
            RefreshToken.device_id == Device.id,
            RefreshToken.user_id == Student.user_id,
            AttendanceProof.version == rule.version,
            Allocation.assignment_id == RollMember.assignment_id,
            AttendanceProof.call_id == call_id,
            AttendanceProof.location_ok,
            AttendanceProof.verified_at.is_(None),
            AttendanceProof.consumed_at > now() - REVIEW_TIME,
            Student.left_on.is_(None),
            User.status == "active",
            Student.hostel_id == block.hostel_id,
            Student.block == block.code,
        )
        .order_by(Student.roll_number)
    )
    return [dict(row) for row in rows.mappings()]


class Confirmation(location.Strict):
    nonce: UUID
    checked_in_person: StrictBool


@router.post("/{call_id}/confirm")
def confirm(
    call_id: UUID,
    body: Confirmation,
    request: Request,
    user: User = Depends(roll_calls.writer),
    db: Session = Depends(get_db),
):
    bid = db.scalar(select(RollCall.block_id).where(RollCall.id == call_id))
    block = roll_calls.assigned_block(db, user, bid)
    sid = db.scalar(
        select(AttendanceProof.student_id).where(
            AttendanceProof.call_id == call_id, AttendanceProof.nonce == body.nonce
        )
    )
    if not sid or not body.checked_in_person:
        raise err(409, "CHECK_REQUIRED", "Check the student's ID in person and refresh the queue.")
    student = lock_user(db, sid)
    hostel = db.get(Hostel, block.hostel_id, with_for_update={"read": True})
    call = open_call(db, call_id, block.id)
    check_placement(db, call, sid)
    proof = db.get(AttendanceProof, (call.id, sid))
    rule = location.latest(db, hostel.id, block.id)
    device = db.get(Device, proof.device_id)
    session = db.get(RefreshToken, proof.session_id, with_for_update={"read": True})
    stamp = now()
    if (
        db.get(AttendanceRecord, (call.id, sid)) is not None
        or proof.nonce != body.nonce
        or proof.verified_at
        or not proof.location_ok
        or not timedelta() <= stamp - proof.consumed_at < REVIEW_TIME
        or stamp >= call.ends_at
        or student.status != "active"
        or student.student.left_on
        or not hostel.active
        or student.student.hostel_id != hostel.id
        or student.student.block != block.code
        or not rule
        or not rule.enabled
        or rule.version != proof.version
        or device.status != "active"
        or device.student_id != sid
        or not session
        or session.revoked_at
        or session.expires_at <= stamp
        or session.user_id != sid
        or session.device_id != device.id
    ):
        raise err(409, "CHECK_EXPIRED", "Refresh the queue. A fresh student check may be needed.")
    proof.verified_at = stamp
    proof.verified_by = user.id
    record = AttendanceRecord(
        call_id=call.id, student_id=sid, status="present", recorded_by=user.id, recorded_at=stamp, revision=1
    )
    db.add(record)
    audit(
        db,
        request,
        user,
        "attendance.recorded",
        "roll_call",
        call.id,
        after={"student_id": str(sid), "status": "present", "revision": 1},
    )
    audit(
        db,
        request,
        user,
        "attendance.identity",
        "roll_call",
        call.id,
        after={"student_id": str(sid), "method": "in_person"},
    )
    db.commit()
    return {"result": "verified", "attendance_marked": True, "attendance": "present"}


@router.get("/latest")
def latest_record(user: User = Depends(location.student), db: Session = Depends(get_db)):
    row = (
        db.execute(
            select(RollCall.starts_at, AttendanceRecord.status, AttendanceRecord.recorded_at)
            .select_from(RollMember)
            .join(RollCall)
            .outerjoin(AttendanceRecord)
            .where(RollMember.student_id == user.id, RollCall.opened_at.is_not(None))
            .order_by(RollCall.starts_at.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def roster_call(db, user, call_id):
    bid = db.scalar(select(RollCall.block_id).where(RollCall.id == call_id))
    block = roll_calls.assigned_block(db, user, bid)
    call = db.get(RollCall, call_id, with_for_update={"read": True})
    if not call.opened_at:
        raise err(409, "NO_ROSTER", "This roll call has no opening roster.")
    return block, call


@router.get("/{call_id}/roster")
def roster(call_id: UUID, user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)):
    block, call = roster_call(db, user, call_id)
    rows = list(
        db.execute(
            select(RollMember, User, Student, AttendanceRecord)
            .select_from(RollMember)
            .join(User, User.id == RollMember.student_id)
            .join(Student, Student.user_id == User.id)
            .outerjoin(
                AttendanceRecord,
                and_(
                    AttendanceRecord.call_id == RollMember.call_id,
                    AttendanceRecord.student_id == RollMember.student_id,
                ),
            )
            .where(RollMember.call_id == call_id)
            .order_by(Student.roll_number)
        )
    )
    active_leaves: dict[UUID, dict] = {}
    if rows and db.scalar(text("SELECT to_regclass('public.leave_requests')")) is not None:
        sids = [m.student_id for m, _, _, _ in rows]
        for lv in db.scalars(
            select(LeaveRequest).where(
                LeaveRequest.student_id.in_(sids),
                LeaveRequest.status.in_(("approved", "out")),
                LeaveRequest.hostel_id == block.hostel_id,
                LeaveRequest.block == block.code,
                LeaveRequest.departure_at < call.ends_at,
                LeaveRequest.expected_return_at > call.starts_at,
            )
        ):
            active_leaves[lv.student_id] = {
                "pass_code": lv.pass_code,
                "kind": lv.kind,
                "status": lv.status,
                "expected_return_at": lv.expected_return_at,
            }
    items = []
    for member, person, student, record in rows:
        visible = user.role == "super_admin" or (
            student.hostel_id == block.hostel_id and student.block == block.code and not student.left_on
        )
        items.append(
            {
                "student_id": member.student_id if visible else None,
                "name": person.name if visible else "Former resident",
                "hostel_member_id": student.hostel_member_id if visible else None,
                "roll_number": student.roll_number if visible else None,
                "status": record.status if record else "pending",
                "revision": record.revision if record else 0,
                "reason": record.reason if record and visible else None,
                "active_leave": active_leaves.get(member.student_id) if visible else None,
            }
        )
    return {
        "closed": roll_calls.status(call, now()) == "closed",
        "finalized": finalized(db, call.id),
        "items": items,
    }


class Decision(location.Strict):
    status: Literal["present", "absent", "late", "leave"]
    revision: int = Field(strict=True, ge=0)
    reason: str = Field(min_length=1, max_length=240)


@router.post("/{call_id}/roster/{student_id}")
def reconcile(
    call_id: UUID,
    student_id: UUID,
    body: Decision,
    request: Request,
    user: User = Depends(roll_calls.writer),
    db: Session = Depends(get_db),
):
    reason = body.reason.strip()
    if not reason:
        raise err(422, "REASON_REQUIRED", "Enter a reason for this decision.")
    block, call = roster_call(db, user, call_id)
    if roll_calls.status(call, now()) != "closed":
        raise err(409, "STILL_OPEN", "Close the roll call before reconciling attendance.")
    if user.role != "super_admin" and finalized(db, call.id):
        raise err(403, "FINALIZED", "Ask a Super Admin to correct a finalized entry.")
    if not db.get(RollMember, (call.id, student_id)):
        raise err(404, "NO_MEMBER", "Student unavailable for this roll call.")
    lock_user(db, student_id)
    student = db.get(Student, student_id)
    if user.role != "super_admin" and (
        student.left_on or student.hostel_id != block.hostel_id or student.block != block.code
    ):
        raise err(403, "FORMER_RESIDENT", "Ask a Super Admin to reconcile this entry.")
    record = db.get(AttendanceRecord, (call.id, student_id))
    revision = record.revision if record else 0
    if revision != body.revision:
        raise err(409, "STALE", "This decision has changed. Refresh the roster.")
    if record and record.status == body.status:
        raise err(409, "UNCHANGED", "Choose a different attendance status.")
    before = {"status": record.status if record else "pending", "revision": revision}
    if not record:
        record = AttendanceRecord(call_id=call.id, student_id=student_id)
        db.add(record)
    pending_review = db.scalar(
        select(Correction)
        .where(
            Correction.call_id == call.id,
            Correction.student_id == student_id,
            Correction.revision == revision,
            Correction.status == "pending",
        )
        .with_for_update()
    )
    if pending_review:
        pending_review.status = "superseded"
        pending_review.reviewed = now()
        pending_review.reviewer = user.id
        pending_review.decision = "Attendance changed during review."
    if finalized(db, call.id):
        push.queue(db, call.id, f"change-{revision + 1}", student_id)
    record.status = body.status
    record.revision = revision + 1
    record.reason = reason
    record.recorded_at = now()
    record.recorded_by = user.id
    audit(
        db,
        request,
        user,
        "attendance.reconciled",
        "roll_call",
        call.id,
        before=before,
        after={
            "student_id": str(student_id),
            "status": body.status,
            "revision": record.revision,
            "reason": reason,
        },
    )
    db.commit()
    return {"status": record.status, "revision": record.revision}


def finalized(db, call_id):
    # Immutable audit event. Serialize with reconciliation using the call row.
    return (
        db.scalar(
            select(AuditLog.id)
            .where(
                AuditLog.action == "attendance.finalized",
                AuditLog.entity == "roll_call",
                AuditLog.entity_id == str(call_id),
            )
            .limit(1)
        )
        is not None
    )


@router.get("/rounds")
def active_rounds(user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)):
    stamp = now()
    return (
        db.execute(
            select(RollCall.id, Hostel.name.label("hostel"), Block.name.label("block"), RollCall.ends_at)
            .select_from(RollCall)
            .join(Block)
            .join(Hostel)
            .where(
                Hostel.active,
                Block.active,
                roll_calls.scope(user, db).predicate(Block),
                RollCall.opened_at <= stamp,
                RollCall.closed_at.is_(None),
                RollCall.ends_at > stamp,
            )
            .order_by(Hostel.name, Block.name)
        )
        .mappings()
        .all()
    )


@router.get("/{call_id}/rooms")
def rooms(call_id: UUID, user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)):
    block, call = roster_call(db, user, call_id)
    live = roll_calls.status(call, now()) == "open"
    checks = {row["roll_number"]: row["nonce"] for row in pending(call_id, user, db)} if live else {}
    approved = set(db.scalars(on_approved_leave(call, block)))
    inventory = {}
    for room, floor in db.execute(
        select(Room, Floor.name)
        .join(
            Floor,
            and_(Floor.hostel_id == Room.hostel_id, Floor.block == Room.block, Floor.level == Room.floor),
        )
        .where(Room.hostel_id == block.hostel_id, Room.block == block.code)
        .order_by(Room.floor, Room.number)
    ):
        inventory[room.id] = dict(
            id=room.id, floor=floor, number=room.number, capacity=room.capacity, beds=[]
        )
    other = 0
    totals = dict(pending=0, present=0, absent=0, leave=0, late=0)
    rows = db.execute(
        select(RollMember, User, Student, Allocation, AttendanceRecord, AttendanceProof.verified_at)
        .select_from(RollMember)
        .join(User, User.id == RollMember.student_id)
        .join(Student, Student.user_id == User.id)
        .outerjoin(Allocation, Allocation.student_id == User.id)
        .outerjoin(
            AttendanceRecord,
            and_(AttendanceRecord.call_id == call_id, AttendanceRecord.student_id == User.id),
        )
        .outerjoin(
            AttendanceProof, and_(AttendanceProof.call_id == call_id, AttendanceProof.student_id == User.id)
        )
        .where(RollMember.call_id == call_id)
        .order_by(RollMember.bed)
    )
    for member, person, student, assignment, record, verified in rows:
        status = record.status if record else "pending"
        totals[status] += 1
        if (
            not assignment
            or assignment.assignment_id != member.assignment_id
            or assignment.room_id not in inventory
            or student.left_on
            or person.status != "active"
            or student.block != block.code
            or student.hostel_id != block.hostel_id
            or member.bed != assignment.bed
            or member.room != inventory[assignment.room_id]["number"]
        ):
            other += 1
            continue
        inventory[assignment.room_id]["beds"].append(
            dict(
                bed=member.bed,
                approved_leave=person.id in approved,
                hostel_member_id=student.hostel_member_id,
                student_id=person.id,
                name=person.name,
                roll_number=student.roll_number,
                status=status,
                revision=record.revision if record else 0,
                source=(
                    "App + ID" if verified and record.revision == 1 and record.reason is None else "Staff"
                )
                if record
                else None,
                nonce=checks.get(student.roll_number) if not record else None,
            )
        )
    return dict(
        block=block.name,
        rooms=list(inventory.values()),
        other=other,
        totals=totals,
        live=live,
        finalized=finalized(db, call_id),
    )


class Target(location.Strict):
    student_id: UUID
    revision: int = Field(strict=True, ge=0)


class RoundDecision(location.Strict):
    room_id: UUID
    targets: list[Target] = Field(min_length=1, max_length=500)
    status: Literal["present", "absent", "leave"]
    reason: str = Field(default="", max_length=240)
    checked_in_person: StrictBool


@router.post("/{call_id}/manual")
def manual(
    call_id: UUID,
    body: RoundDecision,
    request: Request,
    user: User = Depends(roll_calls.writer),
    db: Session = Depends(get_db),
):
    block, call = roster_call(db, user, call_id)
    bulk = len(body.targets) > 1
    reason = body.reason.strip()
    if (
        not body.checked_in_person
        or len({t.student_id for t in body.targets}) != len(body.targets)
        or (bulk and (body.status != "present" or any(t.revision for t in body.targets)))
    ):
        raise err(422, "INVALID_ROUND", "Check each resident. Only pending beds can be marked together.")
    room = db.get(Room, body.room_id)
    if not room or room.hostel_id != block.hostel_id or room.block != block.code:
        raise err(404, "ROOM_UNAVAILABLE", "Choose a room in this block.")
    if roll_calls.status(call, now()) != "open":
        raise err(409, "CALL_CLOSED", "Refresh the roll call.")
    targets = sorted(body.targets, key=lambda t: t.student_id)
    # Lock only members in this room, in stable order across concurrent rounds.
    members = dict(
        db.execute(
            select(RollMember.student_id, RollMember.assignment_id).where(
                RollMember.call_id == call_id, RollMember.room == room.number
            )
        ).all()
    )
    if any(t.student_id not in members for t in targets):
        raise err(409, "STALE", "Refresh this room before marking.")
    ids = [t.student_id for t in targets]
    statuses = dict(
        db.execute(
            select(User.id, User.status).where(User.id.in_(ids)).order_by(User.id).with_for_update()
        ).all()
    )
    placements = {
        p.student_id: p
        for p in db.scalars(
            select(Allocation)
            .where(Allocation.student_id.in_(ids))
            .order_by(Allocation.student_id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    }
    students = {s.user_id: s for s in db.scalars(select(Student).where(Student.user_id.in_(ids)))}
    records = {
        r.student_id: r
        for r in db.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.call_id == call_id, AttendanceRecord.student_id.in_(ids)
            )
        )
    }
    approved = set(
        db.scalars(
            on_approved_leave(call, block).where(LeaveRequest.student_id.in_(ids)).with_for_update(read=True)
        )
    )
    if (bulk and approved) or (body.status == "leave" and not approved):
        raise err(409, "REVIEW_LEAVE", "Review the approved leave status for this resident individually.")
    checks = {row["roll_number"] for row in _pending(call_id, user, db, ids)}
    for target in targets:
        sid = target.student_id
        student = students.get(sid)
        placement = placements.get(sid)
        record = records.get(sid)
        revision = record.revision if record else 0
        if (
            not placement
            or placement.room_id != room.id
            or placement.assignment_id != members[sid]
            or statuses.get(sid) != "active"
            or not student
            or student.left_on
            or student.hostel_id != block.hostel_id
            or student.block != block.code
            or revision != target.revision
            or student.roll_number in checks
            or (record and record.status in (body.status, "leave", "late"))
        ):
            raise err(409, "STALE", "Refresh the room and review the current attendance and ID checks.")
        if revision and not reason:
            raise err(422, "REASON_REQUIRED", "Enter a correction reason.")
        before = dict(status=record.status if record else "pending", revision=revision)
        if not record:
            record = AttendanceRecord(call_id=call_id, student_id=sid)
            db.add(record)
        record.status = body.status
        record.reason = reason or (
            "Approved leave verified" if body.status == "leave" else "In-person room round"
        )
        record.revision = revision + 1
        record.recorded_by = user.id
        record.recorded_at = now()
        audit(
            db,
            request,
            user,
            "attendance.manual",
            "roll_call",
            call.id,
            before=before,
            after=dict(
                student_id=str(sid),
                room_id=str(room.id),
                status=body.status,
                revision=revision + 1,
                reason=record.reason,
                bulk=bulk,
            ),
        )
    if now() >= call.ends_at:
        raise err(409, "CALL_CLOSED", "The roll call has ended.")
    db.commit()
    return dict(saved=len(targets))


@router.post("/{call_id}/finalize")
def finalize(
    call_id: UUID, request: Request, user: User = Depends(roll_calls.writer), db: Session = Depends(get_db)
):
    bid = db.scalar(select(RollCall.block_id).where(RollCall.id == call_id))
    roll_calls.assigned_block(db, user, bid, lock=True)
    call = db.get(RollCall, call_id, with_for_update=True)
    if not call.opened_at or finalized(db, call_id):
        raise err(409, "UNAVAILABLE", "Refresh this roll call.")
    missing = db.scalar(
        select(RollMember.student_id)
        .where(
            RollMember.call_id == call_id,
            ~select(AttendanceRecord.student_id)
            .where(AttendanceRecord.call_id == call_id, AttendanceRecord.student_id == RollMember.student_id)
            .exists(),
        )
        .limit(1)
    )
    if missing:
        raise err(409, "INCOMPLETE", "Review all pending residents before finalizing.")
    if not call.closed_at:
        call.closed_at = min(now(), call.ends_at)
    push.queue(db, call.id, "final")
    enqueue(db, call)
    audit(db, request, user, "attendance.finalized", "roll_call", call.id)
    db.commit()
    return {"finalized": True}
