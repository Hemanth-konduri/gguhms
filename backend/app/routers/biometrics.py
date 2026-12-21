"""Optional identity pilot and supervised checks."""

import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import face
from ..config import settings
from ..db import get_db
from ..deps import audit, bearer, current_user, err, require_roles, scope
from ..identity import clear_identity
from ..lifecycle import lock_user, throttle
from ..models import (
    STAFF_ROLES,
    Device,
    FaceChallenge,
    FaceConsent,
    FaceTemplate,
    Hostel,
    IdentityReview,
    Student,
    User,
    now,
)
from ..security import verify_device_signature

router = APIRouter(prefix="/biometrics", tags=["biometrics"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConsentDecisionIn(Strict):
    decision: Literal["granted", "withdrawn"]
    consent_version: str = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=240)

    @field_validator("consent_version")
    @classmethod
    def valid_version(cls, v: str) -> str:
        if not v.isprintable():
            raise ValueError("Invalid consent version")
        return v

    @field_validator("note")
    @classmethod
    def valid_note(cls, v: str | None) -> str | None:
        if v is not None and not v.isprintable():
            raise ValueError("Invalid note")
        return v or None


class AdminWithdrawIn(Strict):
    reason: str = Field(min_length=1, max_length=240)

    @field_validator("reason")
    @classmethod
    def valid_reason(cls, v: str) -> str:
        if not v.isprintable():
            raise ValueError("Invalid reason")
        return v


def _policy_payload() -> dict:
    return {
        "biometrics_enabled": settings.biometrics_enabled,
        "consent_version": settings.biometric_consent_version,
        "manual_fallback_available": True,
        "notice": (
            "Facial verification is optional and used only for one-to-one hostel attendance checks. "
            "Three photos are processed on the university server and discarded. An encrypted face template stays until withdrawal, rejection, transfer or hostel exit. Consent and review records remain. You can withdraw or request an in-person check at any time."
        ),
    }


def _student_consent_state(db: Session, student: Student) -> dict:
    rows = list(
        db.scalars(
            select(FaceConsent)
            .where(FaceConsent.student_id == student.user_id)
            .order_by(FaceConsent.id.desc())
            .limit(50)
        )
    )
    latest = rows[0] if rows else None
    status = latest.decision if latest else "none"
    current_version_ok = bool(
        latest
        and latest.decision == "granted"
        and latest.consent_version == settings.biometric_consent_version
    )
    template = db.get(FaceTemplate, student.user_id)
    reviews = db.scalars(
        select(IdentityReview)
        .filter_by(student_id=student.user_id)
        .order_by(IdentityReview.submitted_at.desc())
        .limit(20)
    ).all()
    return {
        "notice": _policy_payload()["notice"],
        "reviews": [review_data(item) for item in reviews],
        "enrolled": bool(
            current_version_ok
            and template
            and template.consent_id == latest.id
            and db.get(IdentityReview, template.review_id).status == "confirmed"
        ),
        "student_id": student.user_id,
        "biometrics_enabled": settings.biometrics_enabled,
        "active_consent_version": settings.biometric_consent_version,
        "consent_status": status,
        "consent_version": latest.consent_version if latest else None,
        "consented_for_current_version": current_version_ok,
        "marking_mode": student.marking_mode,
        "manual_fallback_available": True,
        "history": [
            {
                "id": r.id,
                "decision": r.decision,
                "consent_version": r.consent_version,
                "channel": r.channel,
                "created_at": r.created_at,
            }
            for r in rows
        ],
    }


@router.get("/policy")
def get_policy(_: User = Depends(current_user)):
    """Public-to-authenticated-users biometric policy and feature flag state."""
    return _policy_payload()


@router.get("/consent")
def get_own_consent(
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    student = db.get(Student, user.id)
    if student is None or student.left_on is not None:
        raise err(403, "INACTIVE_STUDENT", "Active student record required.")
    return _student_consent_state(db, student)


@router.post("/consent")
def record_own_consent(
    body: ConsentDecisionIn,
    request: Request,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    throttle(db, request, "biometric-consent", str(user.id), 10)
    db.expire_all()
    locked = lock_user(db, user.id)
    current_user(creds, db)
    if locked is None or locked.status != "active":
        raise err(401, "USER_DISABLED", "This account is not active.")
    student = db.get(Student, user.id)
    if student is None or student.left_on is not None:
        raise err(403, "INACTIVE_STUDENT", "Active student record required.")

    if body.decision == "granted":
        if not settings.biometrics_enabled:
            raise err(403, "BIOMETRICS_DISABLED", "Biometric verification is currently disabled.")
        if body.consent_version != settings.biometric_consent_version:
            raise err(
                409,
                "CONSENT_VERSION_MISMATCH",
                "Review and accept the latest biometric consent notice.",
            )
        if _student_consent_state(db, student)["consented_for_current_version"]:
            raise err(409, "ALREADY_GRANTED", "Consent already recorded.")
    clear_identity(db, student)
    record = FaceConsent(
        student_id=student.user_id,
        decision=body.decision,
        consent_version=(
            settings.biometric_consent_version if body.decision == "withdrawn" else body.consent_version
        ),
        channel="mobile",
        recorded_by=user.id,
        note=body.note,
        ip=request.client.host if request.client else None,
    )
    db.add(record)
    audit(
        db,
        request,
        user,
        f"biometrics.consent_{body.decision}",
        "student",
        student.user_id,
        after={
            "consent_version": record.consent_version,
            "channel": record.channel,
            "marking_mode": student.marking_mode,
            "note": body.note,
        },
    )
    db.commit()
    return _student_consent_state(db, student)


@router.get("/students/{student_id}/consent")
def get_student_consent(
    student_id: uuid.UUID,
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    student = db.get(Student, student_id, with_for_update={"read": True})
    if student is None:
        raise err(404, "NOT_FOUND", "Student not found.")
    scope(user, db).check(student.hostel_id, student.block)
    return _student_consent_state(db, student)


@router.post("/students/{student_id}/withdraw")
def withdraw_student_consent(
    student_id: uuid.UUID,
    body: AdminWithdrawIn,
    request: Request,
    user: User = Depends(require_roles("super_admin", "warden")),
    db: Session = Depends(get_db),
):
    """Record a student's consent withdrawal (paper/verbal appeal) and fall back to manual marking."""
    lock_user(db, student_id)
    student = db.get(Student, student_id, with_for_update={"read": True})
    if student is None:
        raise err(404, "NOT_FOUND", "Student not found.")
    scope(user, db).check(student.hostel_id, student.block)
    previous_mode = student.marking_mode
    clear_identity(db, student)
    record = FaceConsent(
        student_id=student.user_id,
        decision="withdrawn",
        consent_version=settings.biometric_consent_version,
        channel="admin_recorded",
        recorded_by=user.id,
        note=body.reason,
        ip=request.client.host if request.client else None,
    )
    db.add(record)
    audit(
        db,
        request,
        user,
        "biometrics.consent_withdrawn",
        "student",
        student.user_id,
        before={"marking_mode": previous_mode},
        after={
            "consent_version": record.consent_version,
            "channel": record.channel,
            "marking_mode": student.marking_mode,
            "note": body.reason,
        },
    )
    db.commit()
    return _student_consent_state(db, student)


def review_data(item):
    return {
        key: getattr(item, key) for key in ("id", "kind", "status", "submitted_at", "decided_at", "outcome")
    }


class ReviewIn(Strict):
    kind: Literal["manual", "appeal"]


class Decision(Strict):
    status: Literal["confirmed", "declined"]
    outcome: str = Field(min_length=3, max_length=240)

    @field_validator("outcome")
    @classmethod
    def printable(cls, value):
        if not value.isprintable():
            raise ValueError("Invalid reason")
        return value


def student_context(db, user, request, creds, action):
    throttle(db, request, action, str(user.id), 8)
    db.expire_all()
    lock_user(db, user.id)
    return current_user(creds, db).student


def pending(db, sid):
    return db.scalar(select(IdentityReview).filter_by(student_id=sid, status="pending"))


@router.post("/reviews")
def submit_review(
    body: ReviewIn,
    request: Request,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    student = student_context(db, user, request, creds, "identity-review")
    if pending(db, user.id):
        raise err(409, "PENDING", "A check is already pending.")
    item = IdentityReview(student_id=student.user_id, kind=body.kind)
    db.add(item)
    db.flush()
    audit(
        db,
        request,
        user,
        "identity.requested",
        "student",
        user.id,
        after={"kind": item.kind, "review": str(item.id)},
    )
    db.commit()
    return review_data(item)


@router.get("/reviews")
def queue(
    status: Literal["pending", "confirmed", "declined", "cancelled"] = "pending",
    offset: int = Query(0, ge=0),
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(IdentityReview, Student, User.name, Hostel.name)
        .select_from(IdentityReview)
        .join(Student, IdentityReview.student_id == Student.user_id)
        .join(User, Student.user_id == User.id)
        .join(Hostel, Hostel.id == Student.hostel_id)
        .where(scope(user, db).predicate(Student), IdentityReview.status == status, Student.left_on.is_(None))
        .order_by(IdentityReview.submitted_at, IdentityReview.id)
        .offset(offset)
        .limit(26)
    ).all()
    return {
        "more": len(rows) > 25,
        "items": [
            dict(
                review_data(item),
                student_id=s.user_id,
                name=name,
                roll=s.roll_number,
                hostel=h,
                block=s.block,
            )
            for item, s, name, h in rows[:25]
        ],
    }


@router.post("/reviews/{review_id}")
def decide(
    review_id: uuid.UUID,
    body: Decision,
    request: Request,
    user: User = Depends(require_roles("warden", "super_admin")),
    db: Session = Depends(get_db),
):
    sid = db.scalar(select(IdentityReview.student_id).where(IdentityReview.id == review_id))
    if not sid:
        raise err(404, "NOT_FOUND", "Request unavailable.")
    lock_user(db, sid)
    student = db.get(Student, sid)
    scope(user, db).check(student.hostel_id, student.block)
    item = db.get(IdentityReview, review_id, with_for_update=True)
    if item.status != "pending" or student.left_on:
        raise err(409, "CLOSED", "Request already closed.")
    if item.kind == "appeal" and user.role != "super_admin":
        raise err(403, "APPEAL", "Appeals require a Super Admin.")
    item.status = body.status
    item.decided_by = user.id
    item.decided_at = now()
    item.outcome = body.outcome
    if item.kind == "enrollment":
        template = db.get(FaceTemplate, sid)
        if body.status == "confirmed":
            state = _student_consent_state(db, student)
            if not (
                settings.biometrics_enabled
                and state["consented_for_current_version"]
                and template
                and template.review_id == item.id
                and template.consent_id == state["history"][0]["id"]
            ):
                raise err(409, "NO_CONSENT", "Enrollment unavailable.")
            student.marking_mode = "biometric"
        elif template:
            db.delete(template)
    elif body.status == "confirmed":
        student.marking_mode = "manual"
    audit(
        db,
        request,
        user,
        "identity." + item.status,
        "student",
        sid,
        after={"kind": item.kind, "review": str(item.id)},
    )
    db.commit()
    return review_data(item)


class Start(Strict):
    purpose: Literal["enroll", "verify"]


class Capture(Strict):
    nonce: uuid.UUID
    signature: str = Field(max_length=256)
    frames: list[str] = Field(min_length=3, max_length=3)

    @field_validator("frames")
    @classmethod
    def sizes(cls, frames):
        if any(not 1 <= len(frame) <= 580000 or not frame.isascii() for frame in frames):
            raise ValueError("Invalid image")
        return frames


def eligible(db, student, purpose):
    if not settings.biometrics_enabled or settings.environment == "production":
        raise err(403, "DISABLED", "Face checks are disabled.")
    state = _student_consent_state(db, student)
    if not state["consented_for_current_version"]:
        raise err(403, "CONSENT", "Review the current consent notice.")
    if purpose == "verify" and not state["enrolled"]:
        raise err(409, "ENROLL", "Complete supervised enrollment first.")
    if purpose == "enroll" and (pending(db, student.user_id) or db.get(FaceTemplate, student.user_id)):
        raise err(409, "PENDING", "Resolve your current enrollment or request first.")
    return state["history"][0]["id"]


@router.post("/challenge")
def challenge(
    body: Start,
    request: Request,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    student = student_context(db, user, request, creds, "face-start")
    consent = eligible(db, student, body.purpose)
    old = db.get(FaceChallenge, user.id)
    if old:
        db.delete(old)
        db.flush()
    poses = secrets.choice(["center,left,right", "center,right,left"])
    token = FaceChallenge(
        student_id=user.id,
        session_id=db.info["auth_session"],
        consent_id=consent,
        purpose=body.purpose,
        poses=poses,
    )
    db.add(token)
    db.commit()
    return {"nonce": token.nonce, "poses": poses.split(","), "seconds": 90}


@router.post("/capture")
def capture(
    body: Capture,
    request: Request,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    student = student_context(db, user, request, creds, "face-capture")
    token = db.get(FaceChallenge, user.id)
    if (
        not token
        or token.nonce != body.nonce
        or token.session_id != db.info["auth_session"]
        or not timedelta(0) <= now() - token.issued_at <= timedelta(seconds=90)
    ):
        raise err(409, "EXPIRED", "Start a new check.")
    consent = eligible(db, student, token.purpose)
    if consent != token.consent_id:
        raise err(409, "CHANGED", "Start a new check.")
    device = db.scalar(select(Device).filter_by(student_id=user.id, status="active"))
    digest = hashlib.sha256(".".join(body.frames).encode()).hexdigest()
    message = f"face-v1:{token.purpose}:{token.nonce}:{digest}".encode()
    if not device or not verify_device_signature(device.key_alg, device.public_key, message, body.signature):
        raise err(403, "SIGNATURE", "Use the linked phone.")
    db.delete(token)
    stored = db.get(FaceTemplate, user.id)
    review_id = stored.review_id if stored else uuid.uuid4()
    try:
        blob = face.evaluate(
            body.frames,
            token.poses.split(","),
            user.id,
            consent,
            review_id,
            stored.ciphertext if stored else None,
        )
    except Exception:
        # Never include captured bytes, embeddings or decoder details in responses/logs.
        audit(db, request, user, "identity.failed", "student", user.id)
        db.commit()
        raise err(
            422, "CHECK_FAILED", "Unable to confirm. Try again or request an in-person check."
        ) from None
    if token.purpose == "enroll":
        db.add(IdentityReview(id=review_id, student_id=user.id, kind="enrollment"))
        db.flush()
        db.add(FaceTemplate(student_id=user.id, review_id=review_id, consent_id=consent, ciphertext=blob))
    audit(db, request, user, "identity." + token.purpose, "student", user.id)
    db.commit()
    return {"status": "pending" if token.purpose == "enroll" else "verified", "attendance_marked": False}
