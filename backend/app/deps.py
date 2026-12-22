"""Request dependencies: current user, role checks, hostel scope, audit."""

import uuid
from dataclasses import dataclass
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import event, or_, select, true, tuple_
from sqlalchemy.orm import Session

from . import coverage_policy
from .db import get_db
from .models import (
    AuditLog,
    Block,
    ChiefCategory,
    Device,
    Hostel,
    RefreshToken,
    User,
    WardenBlock,
    WardenHostel,
    now,
)
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def lock_session(db: Session) -> None:
    """Read fresh state after waits and serialize the write with logout."""
    uid, role, did = db.info["auth_actor"]
    expiry = db.scalar(
        select(RefreshToken.expires_at)
        .join(User, User.id == RefreshToken.user_id)
        .where(
            RefreshToken.id == db.info["auth_session"],
            RefreshToken.user_id == uid,
            RefreshToken.device_id == did,
            RefreshToken.revoked_at.is_(None),
            User.status == "active",
            User.role == role,
        )
        .with_for_update(read=True, of=RefreshToken)
    )
    if not expiry or expiry <= now():
        raise err(401, "SESSION_ENDED", "Sign in again.")


def _check_write(db: Session) -> None:
    if db.in_nested_transaction():
        return
    if db.info.get("ending_session") is not db.get_transaction():
        lock_session(db)


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise err(401, "NOT_AUTHENTICATED", "Login required.")
    try:
        claims = decode_access_token(creds.credentials)
        uid, sid = uuid.UUID(claims["sub"]), uuid.UUID(claims["sid"])
        did = uuid.UUID(claims["did"]) if claims.get("did") else None
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
        raise err(401, "TOKEN_INVALID", "Session expired. Please log in again.") from None
    session = db.get(RefreshToken, sid)
    if (
        not session
        or session.user_id != uid
        or session.device_id != did
        or session.revoked_at
        or session.expires_at <= now()
    ):
        raise err(401, "SESSION_ENDED", "Please sign in again.")
    user = db.get(User, uid)
    if user is None or user.status != "active" or user.role != claims["role"]:
        raise err(401, "USER_DISABLED", "This account is not active.")
    if user.role == "student":
        # A student's token is only valid while the device it was issued to is still bound.
        device = db.get(Device, did) if did else None
        if device is None or device.status != "active" or device.student_id != user.id:
            raise err(401, "DEVICE_NOT_BOUND", "This phone is no longer linked to your account.")
        if user.student is None or user.student.left_on is not None:
            raise err(401, "USER_DISABLED", "This account is not active.")
    if "auth_session" not in db.info:
        db.info["auth_session"] = sid
        db.info["auth_actor"] = (uid, user.role, did)
        event.listen(db, "before_commit", _check_write)
    return user


def require_roles(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise err(403, "FORBIDDEN", "You do not have permission for this action.")
        return user

    return dep


@dataclass(frozen=True)
class Scope:
    unrestricted: bool = False
    whole: frozenset[uuid.UUID] = frozenset()
    blocks: frozenset[tuple[uuid.UUID, str]] = frozenset()

    def full(self, hid):
        return self.unrestricted or hid in self.whole

    def visible(self):
        return None if self.unrestricted else self.whole | {hid for hid, _ in self.blocks}

    def predicate(self, model):
        if self.unrestricted:
            return true()
        code = model.code if model is Block else model.block
        return or_(model.hostel_id.in_(self.whole), tuple_(model.hostel_id, code).in_(self.blocks))

    def check(self, hid, code):
        if not self.full(hid) and (hid, code) not in self.blocks:
            raise err(403, "FORBIDDEN_BLOCK", "This location is outside your assignment.")


def scope(user: User, db: Session) -> Scope:
    """Only super admins have unbounded access. Missing grants never mean all."""
    if user.role == "super_admin":
        return Scope(unrestricted=True)
    key = ("scope", user.id, user.role)
    if key in db.info:
        return db.info[key]
    # Keep assignment changes serialized with scoped operations. Recheck the
    # session after waiting for a concurrent role or assignment update.
    actor = db.scalar(
        select(User.id)
        .where(User.id == user.id, User.status == "active", User.role == user.role)
        .with_for_update(read=True)
    )
    if not actor or not db.scalar(
        select(RefreshToken.id).where(
            RefreshToken.id == db.info.get("auth_session"),
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now(),
        )
    ):
        raise err(401, "SESSION_ENDED", "Please sign in again.")
    result = Scope()
    active_hostels = select(Hostel.id).where(Hostel.active)
    if user.role == "chief_warden":
        categories = select(ChiefCategory.category).where(ChiefCategory.chief_id == user.id)
        result = Scope(whole=frozenset(db.scalars(active_hostels.where(Hostel.category.in_(categories)))))
    if user.role == "warden":
        temporary = coverage_policy.active_for(db, user.id)
        if temporary:
            # A long import or a write waiting for another lock may cross an expiry.
            @event.listens_for(db, "before_commit")
            def recheck(session):
                if session.in_nested_transaction():
                    return
                current = {c.id for c in coverage_policy.active_for(session, user.id)}
                if any(c.id not in current for c in temporary):
                    raise err(409, "COVERAGE_CHANGED", "Temporary access changed. Refresh and try again.")

        whole = frozenset(
            db.scalars(
                select(WardenHostel.hostel_id).where(
                    WardenHostel.warden_id == user.id, WardenHostel.hostel_id.in_(active_hostels)
                )
            )
        )
        rows = db.execute(
            select(Block.hostel_id, Block.code)
            .join(WardenBlock, WardenBlock.block_id == Block.id)
            .where(WardenBlock.warden_id == user.id, Block.active, Block.hostel_id.in_(active_hostels))
        )
        result = Scope(
            whole=whole.union(c.hostel_id for c in temporary if c.block is None),
            blocks=frozenset((h, b) for h, b in rows).union(
                (c.hostel_id, c.block) for c in temporary if c.block is not None
            ),
        )
    db.info[key] = result
    return result


def allowed_hostel_ids(user: User, db: Session):
    """Parent directory only. Always filter underlying records with Scope.predicate."""
    return scope(user, db).visible()


def check_hostel_access(user: User, db: Session, hostel_id: uuid.UUID) -> None:
    if not scope(user, db).full(hostel_id):
        raise err(403, "FORBIDDEN_HOSTEL", "This hostel is not assigned to you.")


def audit(
    db: Session,
    request: Request | None,
    actor: User | None,
    action: str,
    entity: str,
    entity_id: Any = None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    """Adds an audit row to the current transaction; the caller commits."""

    def redact(data):
        private = {
            "email",
            "phone",
            "parent_phone",
            "parent_name",
            "date_of_birth",
            "password",
            "note",
            "file",
            "otp",
            "code_hash",
            "password_hash",
            "current_password",
            "access_token",
            "refresh_token",
            "token_hash",
            "api_key",
            "brevo_api_key",
            "database_url",
            "authorization",
            "smtp_password",
            "ciphertext",
            "frames",
            "old_code",
            "new_code",
            "old_hash",
            "new_hash",
            "dev_otp",
            "cookie",
            "set_cookie",
            "token",
            "secret",
            "jwt_secret",
            "otp_secret",
            "push_key",
            "private_key",
            "public_key",
            "signature",
            "device_uid",
            "decision_note",
            "guardian_email",
            "bssid",
            "bssids",
            "polygon",
            "latitude",
            "longitude",
            "lat_e7",
            "lng_e7",
            "roll_number",
            "model",
        }
        if isinstance(data, dict):
            return {
                k: "[redacted]" if str(k).strip().casefold().replace("-", "_") in private else redact(v)
                for k, v in data.items()
            }
        if isinstance(data, (list, tuple)):
            return [redact(item) for item in data]
        return data

    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            before=redact(before),
            after=redact(after),
            ip=request.client.host if request and request.client else None,
        )
    )
