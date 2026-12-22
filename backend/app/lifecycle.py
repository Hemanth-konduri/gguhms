"""Serialize security changes on the target user before locking any child row."""

from datetime import timedelta

from sqlalchemy import case, delete, select, update
from sqlalchemy.dialects.postgresql import insert

from .deps import err, lock_session
from .models import (
    AuthLimit,
    DeviceChangeRequest,
    EmailChange,
    FaceChallenge,
    OtpCode,
    PushTarget,
    RefreshToken,
    User,
    now,
)
from .security import hash_otp


def lock_user(db, uid):
    return db.scalar(
        select(User).where(User.id == uid).with_for_update().execution_options(populate_existing=True)
    )


def cancel_pending(db, uid):
    db.execute(
        update(DeviceChangeRequest)
        .where(DeviceChangeRequest.student_id == uid, DeviceChangeRequest.status == "pending")
        .values(status="cancelled", decided_at=now())
    )


def invalidate_location(db, uid):
    from .models import LocationChallenge

    db.execute(delete(LocationChallenge).where(LocationChallenge.student_id == uid))


def invalidate(db, uid):
    if db.info.get("auth_actor", (None,))[0] == uid:
        # A password or email change deliberately revokes its own session.
        lock_session(db)
        db.info["ending_session"] = db.get_transaction()
    invalidate_location(db, uid)
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == uid, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now())
    )
    db.execute(update(OtpCode).where(OtpCode.user_id == uid, OtpCode.used_at.is_(None)).values(used_at=now()))
    db.execute(delete(FaceChallenge).where(FaceChallenge.student_id == uid))
    db.execute(
        delete(PushTarget).where(
            PushTarget.session_id.in_(select(RefreshToken.id).where(RefreshToken.user_id == uid))
        )
    )
    db.execute(delete(EmailChange).where(EmailChange.user_id == uid))
    cancel_pending(db, uid)


def throttle(db, request, action, identifier, limit):
    """Atomic Postgres counters across workers. Persist even on failed requests."""
    stamp = now()
    source = request.client.host if request.client else "unknown"
    buckets = [("account:" + identifier.strip().casefold(), limit)]
    uid, role, device = db.info.get("auth_actor", (None, None, None))
    # Bound students share campus NAT. Preserve source limits on every login and anonymous request.
    if not (
        action in {"attendance-start", "attendance-check"}
        and role == "student"
        and device
        and str(uid) == identifier
        and db.info.get("auth_session")
    ):
        buckets.insert(0, ("source:" + source, 120))
    for bucket, maximum in buckets:
        key = hash_otp(action, bucket)
        expired = AuthLimit.started <= stamp - timedelta(minutes=15)
        count = db.scalar(
            insert(AuthLimit)
            .values(key=key, started=stamp, count=1)
            .on_conflict_do_update(
                index_elements=[AuthLimit.key],
                set_={
                    "started": case((expired, stamp), else_=AuthLimit.started),
                    "count": case((expired, 1), else_=AuthLimit.count + 1),
                },
            )
            .returning(AuthLimit.count)
        )
        if count > maximum:
            db.commit()
            raise err(429, "AUTH_LIMIT", "Too many attempts. Try again later.")
    db.commit()
