"""Only Super Admins can authorize absence recipients."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictBool
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..absence import policy
from ..config import settings
from ..db import get_db
from ..deps import audit, err, require_roles
from ..lifecycle import lock_user
from ..models import AbsenceMail, AbsencePolicy, Block, Guardian, Hostel, RollCall, User, now

router = APIRouter(prefix="/absence-mail", tags=["absence mail"])
admin = require_roles("super_admin")


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0, le=2147483646)
    recipients: list[Literal["student", "guardian", "warden", "chief_warden", "super_admin"]] = Field(
        max_length=5
    )
    delay: int = Field(ge=0, le=1440)


class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(strict=True, ge=0)
    email: EmailStr | None = Field(max_length=254)
    authorized: StrictBool


@router.get("")
def read(user: User = Depends(admin), db: Session = Depends(get_db)):
    rule = policy(db)
    return dict(
        revision=rule.revision if rule else 0,
        delay=rule.delay if rule else 30,
        recipients=rule.recipients if rule else [],
        running=settings.environment == "production"
        and not settings.dev_mode
        and settings.mail_provider != "disabled",
    )


@router.post("")
def save(body: Preferences, request: Request, user: User = Depends(admin), db: Session = Depends(get_db)):
    rule = policy(db)
    if (rule.revision if rule else 0) != body.revision:
        raise err(409, "STALE", "Reload the settings before saving.")
    if len(set(body.recipients)) != len(body.recipients):
        raise err(422, "DUPLICATE", "Choose each group once.")
    statement = (
        insert(AbsencePolicy)
        .values(revision=body.revision + 1, recipients=body.recipients, delay=body.delay, changed_by=user.id)
        .on_conflict_do_nothing()
        .returning(AbsencePolicy.revision)
    )
    if not db.scalar(statement):
        raise err(409, "STALE", "Reload the settings before saving.")
    db.execute(
        update(AbsenceMail).where(AbsenceMail.state == "queued").values(state="cancelled", updated=now())
    )
    audit(
        db,
        request,
        user,
        "absence.policy",
        "absence_policy",
        body.revision + 1,
        after=dict(groups=body.recipients, delay=body.delay),
    )
    db.commit()
    return read(user, db)


@router.get("/history")
def history(offset: int = Query(0, ge=0), user: User = Depends(admin), db: Session = Depends(get_db)):
    jobs = (
        db.execute(
            select(
                AbsenceMail.id,
                AbsenceMail.kind,
                AbsenceMail.attempts,
                AbsenceMail.state,
                AbsenceMail.updated,
                AbsenceMail.due,
                RollCall.starts_at,
                Block.name.label("block"),
                Hostel.name.label("hostel"),
                User.name.label("name"),
            )
            .select_from(AbsenceMail)
            .join(User, User.id == AbsenceMail.recipient_id)
            .join(RollCall, RollCall.id == AbsenceMail.call_id)
            .join(Block, Block.id == RollCall.block_id)
            .join(Hostel, Hostel.id == Block.hostel_id)
            .order_by(AbsenceMail.updated.desc(), AbsenceMail.id)
            .offset(offset)
            .limit(51)
        )
        .mappings()
        .all()
    )
    counts = dict(db.execute(select(AbsenceMail.state, func.count()).group_by(AbsenceMail.state)).all())
    return dict(items=jobs[:50], more=len(jobs) > 50, counts=counts)


@router.get("/guardian/{sid}")
def guardian(sid: UUID, user: User = Depends(admin), db: Session = Depends(get_db)):
    row = db.get(Guardian, sid)
    return dict(email=row.email if row else None, revision=row.revision if row else 0)


@router.post("/guardian/{sid}")
def change_guardian(
    sid: UUID, body: Contact, request: Request, user: User = Depends(admin), db: Session = Depends(get_db)
):
    student = lock_user(db, sid)
    if not student or student.role != "student":
        raise err(404, "UNAVAILABLE", "Student unavailable.")
    if body.email and (
        not body.authorized
        or student.student.left_on
        or student.status != "active"
        or body.email.lower() == (student.email or "").lower()
    ):
        raise err(
            422, "AUTHORIZATION", "Confirm an authorized, separate guardian address for an active resident."
        )
    row = db.get(Guardian, sid)
    if (row.revision if row else 0) != body.revision:
        raise err(409, "STALE", "Reload the contact before saving.")
    if not row:
        row = Guardian(student_id=sid)
        db.add(row)
    row.revision = body.revision + 1
    row.email = body.email
    db.execute(
        update(AbsenceMail)
        .where(AbsenceMail.state == "queued", AbsenceMail.recipient_id == sid, AbsenceMail.kind == "guardian")
        .values(state="cancelled", updated=now())
    )
    audit(
        db,
        request,
        user,
        "absence.guardian",
        "student",
        sid,
        after=dict(authorized=bool(body.email), revision=row.revision),
    )
    db.commit()
    return guardian(sid, user, db)
