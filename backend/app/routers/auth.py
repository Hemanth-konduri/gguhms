"""Login: OTP for everyone, password + OTP for staff, device binding for students."""

import hmac
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .. import coverage_policy
from ..config import settings
from ..db import get_db
from ..deps import audit, bearer, current_user, err, require_roles
from ..lifecycle import cancel_pending, invalidate, lock_user, throttle
from ..models import (
    STAFF_ROLES,
    Allocation,
    Block,
    ChiefCategory,
    Device,
    DeviceChangeRequest,
    Hostel,
    OtpCode,
    PushTarget,
    RefreshToken,
    Room,
    Student,
    User,
    WardenBlock,
    WardenHostel,
)
from ..notify import send_code
from ..schemas import OtpRequest, OtpVerify, PasswordChange, RefreshIn, TokenPair
from ..security import (
    decode_access_token,
    hash_otp,
    hash_password,
    hash_refresh_token,
    make_access_token,
    new_otp,
    new_refresh_token,
    verify_device_signature,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def find_user(db: Session, identifier: str) -> User | None:
    ident = identifier.strip()
    if "@" in ident:
        return db.scalar(
            select(User)
            .where(func.lower(User.email) == ident.lower(), User.role != "student")
            .with_for_update()
        )
    uid = db.scalar(select(Student.user_id).where(func.upper(Student.roll_number) == ident.upper()))
    return lock_user(db, uid) if uid else None


DUMMY = hash_password("invalid-login-placeholder")


def cookie_name():
    return "__Host-hostel" if settings.environment == "production" else "hostel_dev"


def browser(request):
    origin = request.headers.get("origin")
    web = request.headers.get("x-hostel-client") == "admin"
    if (origin is not None or web) and (not web or origin not in settings.cors_origins):
        raise err(403, "ORIGIN", "Untrusted browser request.")
    return web


def issue_tokens(db, user, device, web, response, row=None):
    token, token_hash = new_refresh_token()
    if row is None:
        row = RefreshToken(
            user_id=user.id,
            device_id=device.id if device else None,
            expires_at=_utcnow() + timedelta(days=settings.refresh_days),
        )
        db.add(row)
    row.token_hash = token_hash
    db.flush()
    if web:
        response.set_cookie(
            cookie_name(),
            token,
            httponly=True,
            secure=settings.environment == "production",
            samesite="strict",
            path="/",
            max_age=int((row.expires_at - _utcnow()).total_seconds()),
        )
    return TokenPair(
        access_token=make_access_token(user.id, user.role, row.device_id, row.id),
        refresh_token=None if web else token,
        role=user.role,
        user_id=user.id,
        name=user.name,
    )


@router.post("/otp/request")
def request_otp(body: OtpRequest, request: Request, db: Session = Depends(get_db)):
    browser(request)
    throttle(db, request, "request", body.identifier, settings.otp_max_requests_per_15min)
    user = find_user(db, body.identifier)
    generic = {"sent": True}
    if "@" in body.identifier:
        ok = verify_password(body.password or "", user.password_hash if user else DUMMY)
        if not ok or not user or user.status != "active":
            if user:
                audit(db, request, user, "auth.password_failed", "user", user.id)
                db.commit()
            raise err(401, "BAD_CREDENTIALS", "Email or password is incorrect.")
    if (
        not user
        or user.status != "active"
        or not user.email
        or (user.role == "student" and user.student.left_on)
    ):
        return generic
    db.execute(
        update(OtpCode).where(OtpCode.user_id == user.id, OtpCode.used_at.is_(None)).values(used_at=_utcnow())
    )
    code = new_otp()
    db.add(
        OtpCode(
            user_id=user.id,
            code_hash=hash_otp(user.id, code),
            expires_at=_utcnow() + timedelta(seconds=settings.otp_ttl_seconds),
        )
    )
    db.flush()
    send_code(user.email, code, "Sign in to hostel attendance.")
    db.commit()
    return {**generic, "dev_otp": code} if settings.dev_mode else generic


@router.post("/otp/verify", response_model=TokenPair, response_model_exclude_none=True)
def verify_otp(body: OtpVerify, request: Request, response: Response, db: Session = Depends(get_db)):
    web = browser(request)
    throttle(db, request, "verify", body.identifier, 25)
    bad = err(401, "OTP_INVALID", "The code is incorrect or has expired.")
    user = find_user(db, body.identifier)
    if user is None or user.status != "active":
        raise bad
    otp = db.scalar(
        select(OtpCode)
        .where(OtpCode.user_id == user.id, OtpCode.used_at.is_(None), OtpCode.expires_at > _utcnow())
        .order_by(OtpCode.created_at.desc())
        .with_for_update()
    )
    if otp is None:
        raise bad
    if otp.attempts >= settings.otp_max_attempts:
        raise err(429, "OTP_LOCKED", "Too many wrong attempts. Request a new code.")
    if not hmac.compare_digest(otp.code_hash, hash_otp(user.id, body.otp)):
        otp.attempts += 1
        db.commit()
        raise bad

    device: Device | None = None
    if user.role == "student":
        if web:
            raise err(403, "MOBILE_REQUIRED", "Use the mobile app.")
        student = user.student
        if student.left_on is not None:
            raise bad
        proof = body.device
        if proof is None:
            raise err(400, "DEVICE_REQUIRED", "Students must log in from the mobile app.")
        message = f"{body.identifier.strip()}:{body.otp}".encode()
        if not verify_device_signature(proof.key_alg, proof.public_key, message, proof.signature):
            raise err(400, "DEVICE_PROOF_INVALID", "This phone could not prove its identity.")
        otp.used_at = _utcnow()
        active = db.scalar(
            select(Device).where(Device.student_id == student.user_id, Device.status == "active")
        )
        previous = db.scalar(select(Device.id).where(Device.student_id == student.user_id).limit(1))
        if active is None and previous is None:
            device = Device(
                student_id=student.user_id,
                device_uid=proof.device_uid,
                platform=proof.platform,
                model=proof.model,
                key_alg=proof.key_alg,
                public_key=proof.public_key,
            )
            db.add(device)
            db.flush()
            audit(
                db,
                request,
                user,
                "device.bound",
                "device",
                device.id,
                after={"platform": proof.platform, "model": proof.model},
            )
        elif active and active.key_alg == proof.key_alg and active.public_key == proof.public_key:
            device = active
        else:
            # A different phone: queue a request for the warden and refuse the login.
            cancel_pending(db, user.id)
            pending = DeviceChangeRequest(
                student_id=user.id,
                device_uid=proof.device_uid,
                platform=proof.platform,
                model=proof.model,
                key_alg=proof.key_alg,
                public_key=proof.public_key,
            )
            db.add(pending)
            db.flush()
            audit(
                db,
                request,
                user,
                "device.change_requested",
                "device_change_request",
                pending.id,
                after={"platform": proof.platform, "model": proof.model},
            )
            db.commit()
            raise err(
                409,
                "DEVICE_CHANGE_PENDING",
                "Your account is linked to another phone. A request has been sent to your warden.",
            )
    else:
        otp.used_at = _utcnow()

    tokens = issue_tokens(db, user, device, web, response)
    audit(db, request, user, "auth.login", "user", user.id)
    db.commit()
    return tokens


def session_row(db, body, request):
    web = browser(request)
    raw = request.cookies.get(cookie_name()) if web else body.refresh_token
    if not raw:
        return web, None
    row = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw)).with_for_update()
    )
    return web, row


@router.post("/refresh", response_model=TokenPair, response_model_exclude_none=True)
def refresh(body: RefreshIn, request: Request, response: Response, db: Session = Depends(get_db)):
    web, row = session_row(db, body, request)
    if not row or row.revoked_at or row.expires_at <= _utcnow():
        raise err(401, "TOKEN_INVALID", "Session expired. Please log in again.")
    user = db.get(User, row.user_id)
    if not user or user.status != "active":
        raise err(401, "USER_DISABLED", "Account inactive.")
    device = db.get(Device, row.device_id) if row.device_id else None
    if user.role == "student" and (
        web or not device or device.student_id != user.id or device.status != "active" or user.student.left_on
    ):
        raise err(401, "DEVICE_NOT_BOUND", "Phone no longer linked.")
    tokens = issue_tokens(db, user, device, web, response, row)
    db.commit()
    return tokens


@router.post("/logout")
def logout(body: RefreshIn, request: Request, response: Response, db: Session = Depends(get_db)):
    web, row = session_row(db, body, request)
    ended = [row.id] if row else []
    if row and not row.revoked_at:
        row.revoked_at = _utcnow()
    # A concurrent refresh may already have rotated the supplied secret.
    # The signed access credential still identifies the same session.
    authorization = request.headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        try:
            claims = decode_access_token(authorization[7:])
            sid = uuid.UUID(claims["sid"])
            uid = uuid.UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
            pass
        else:
            ended.append(sid)
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.id == sid, RefreshToken.user_id == uid, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=_utcnow())
            )
    if ended:
        db.execute(delete(PushTarget).where(PushTarget.session_id.in_(ended)))
    db.commit()
    if web:
        response.delete_cookie(
            cookie_name(),
            path="/",
            secure=settings.environment == "production",
            httponly=True,
            samesite="strict",
        )
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = {"id": user.id, "name": user.name, "role": user.role, "email": user.email, "phone": user.phone}
    if user.role == "student":
        s, hostel, bed, floor = db.execute(
            select(Student, Hostel.name, Allocation.bed, Room.floor)
            .join(Hostel, Hostel.id == Student.hostel_id)
            .outerjoin(Allocation, Allocation.student_id == Student.user_id)
            .outerjoin(Room, Room.id == Allocation.room_id)
            .where(Student.user_id == user.id)
        ).one()
        out["student"] = {
            "hostel": hostel,
            "floor": floor,
            "bed": bed,
            "roll_number": s.roll_number,
            "hostel_member_id": s.hostel_member_id,
            "hostel_id": s.hostel_id,
            "block": s.block,
            "room": s.room,
            "marking_mode": s.marking_mode,
            "personal_email": s.personal_email,
            "date_of_birth": str(s.date_of_birth) if s.date_of_birth else None,
            "academic_year": s.academic_year,
            "department": s.department,
            "branch": s.branch,
            "section": s.section,
            "parent_name": s.parent_name,
            "parent_phone": s.parent_phone,
            "profile_complete": all(
                bool(v)
                for v in (
                    s.hostel_member_id,
                    s.date_of_birth,
                    s.academic_year,
                    s.department,
                    s.branch,
                    s.section,
                    s.parent_name,
                    s.parent_phone,
                    user.phone,
                )
            ),
        }
    elif user.role == "warden":
        out["temporary_coverage"] = [
            {"id": c.id, "hostel_id": c.hostel_id, "block": c.block, "ends_at": c.ends_at}
            for c in coverage_policy.active_for(db, user.id)
        ]
        out["server_time"] = coverage_policy.now()
        out["block_ids"] = list(
            db.scalars(
                select(WardenBlock.block_id)
                .join(Block, Block.id == WardenBlock.block_id)
                .join(Hostel, Hostel.id == Block.hostel_id)
                .where(WardenBlock.warden_id == user.id, Block.active, Hostel.active)
            )
        )
        out["hostel_ids"] = list(
            db.scalars(
                select(WardenHostel.hostel_id)
                .join(Hostel, Hostel.id == WardenHostel.hostel_id)
                .where(WardenHostel.warden_id == user.id, Hostel.active)
            )
        )
    elif user.role == "chief_warden":
        out["categories"] = list(
            db.scalars(select(ChiefCategory.category).where(ChiefCategory.chief_id == user.id))
        )
    return out


@router.post("/password")
def change_password(
    body: PasswordChange,
    request: Request,
    actor: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    throttle(db, request, "password", str(actor.id), 5)
    db.expire_all()
    user = lock_user(db, actor.id)
    current_user(creds, db)
    if user.status != "active" or not verify_password(body.current_password, user.password_hash):
        raise err(403, "INCORRECT_PASSWORD", "Check your current password.")
    if body.current_password == body.password:
        raise err(400, "SAME_PASSWORD", "Choose a different password.")
    user.password_hash = hash_password(body.password)
    invalidate(db, user.id)
    audit(db, request, user, "auth.password_changed", "user", user.id)
    db.commit()
    return {"ok": True}
