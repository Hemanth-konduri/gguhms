"""Phone-change requests: created automatically at login from a new phone, decided by a warden."""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, err, require_roles, scope
from ..lifecycle import invalidate, lock_user
from ..models import STAFF_ROLES, Device, DeviceChangeRequest, Student, User, now
from ..schemas import DecisionIn, DeviceChangeOut

router = APIRouter(prefix="/device-change-requests", tags=["devices"])


def _out(r: DeviceChangeRequest, s: Student) -> DeviceChangeOut:
    return DeviceChangeOut(
        id=r.id,
        student_id=r.student_id,
        student_name=s.user.name,
        roll_number=s.roll_number,
        platform=r.platform,
        model=r.model,
        status=r.status,
        created_at=r.created_at,
        decision_note=r.decision_note,
    )


@router.get("", response_model=list[DeviceChangeOut])
def list_requests(
    status: str = "pending", user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)
):
    q = (
        select(DeviceChangeRequest, Student)
        .join(Student, Student.user_id == DeviceChangeRequest.student_id)
        .where(DeviceChangeRequest.status == status)
        .order_by(DeviceChangeRequest.created_at.desc())
    )
    if status == "pending":
        q = q.where(DeviceChangeRequest.created_at > now() - timedelta(hours=24), Student.left_on.is_(None))
    q = q.where(scope(user, db).predicate(Student))
    rows = [_out(r, s) for r, s in db.execute(q)]
    if user.role != "super_admin":
        for row in rows:
            row.decision_note = None
    return rows


@router.post("/{request_id}/decision", response_model=DeviceChangeOut)
def decide(
    request_id: uuid.UUID,
    body: DecisionIn,
    request: Request,
    user: User = Depends(require_roles("super_admin", "warden")),
    db: Session = Depends(get_db),
):
    uid = db.scalar(select(DeviceChangeRequest.student_id).where(DeviceChangeRequest.id == request_id))
    target = lock_user(db, uid) if uid else None
    r = db.scalar(select(DeviceChangeRequest).where(DeviceChangeRequest.id == request_id).with_for_update())
    if r is None:
        raise err(404, "NOT_FOUND", "Request not found.")
    student = db.get(Student, r.student_id)
    scope(user, db).check(student.hostel_id, student.block)
    if (
        not target
        or target.status != "active"
        or student.left_on
        or r.created_at <= now() - timedelta(hours=24)
    ):
        raise err(409, "INELIGIBLE", "Expired or ineligible request.")
    if r.status != "pending":
        raise err(409, "ALREADY_DECIDED", "This request has already been decided.")
    r.status = "approved" if body.approve else "rejected"
    r.decided_by, r.decided_at, r.decision_note = user.id, now(), body.note
    if body.approve:
        for d in db.scalars(
            select(Device).where(Device.student_id == r.student_id, Device.status == "active")
        ):
            d.status, d.revoked_at = "revoked", now()
        db.flush()
        invalidate(db, r.student_id)
        db.flush()  # old device must be revoked before the new active one is inserted
        db.add(
            Device(
                student_id=r.student_id,
                device_uid=r.device_uid,
                platform=r.platform,
                model=r.model,
                key_alg=r.key_alg,
                public_key=r.public_key,
            )
        )
    audit(
        db,
        request,
        user,
        f"device.change_{r.status}",
        "device_change_request",
        r.id,
        after={"student_id": str(r.student_id), "note": body.note},
    )
    db.commit()
    return _out(r, student)
