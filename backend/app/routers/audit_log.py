import csv
import io
import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import err, require_roles
from ..models import (
    STAFF_ROLES,
    AuditLog,
    AuthLimit,
    DeviceChangeRequest,
    EmailChange,
    RefreshToken,
    Student,
    User,
    now,
)
from ..schemas import AuditOut

router = APIRouter(prefix="/audit-log", tags=["audit"])


def _safe_csv(value: object) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def _apply_filters(
    q,
    action: str | None,
    entity: str | None,
    actor_id: uuid.UUID | None,
    entity_id: str | None,
    date_from: date | None,
    date_to: date | None,
):
    if date_from and date_to and date_to < date_from:
        raise err(400, "DATE_RANGE", "End date must be on or after start date.")
    if action and action.strip():
        q = q.where(AuditLog.action.icontains(action.strip(), autoescape=True))
    if entity:
        q = q.where(AuditLog.entity == entity)
    if actor_id:
        q = q.where(AuditLog.actor_id == actor_id)
    if entity_id:
        q = q.where(AuditLog.entity_id == entity_id)
    if date_from:
        start = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        q = q.where(AuditLog.at >= start)
    if date_to and date_to != date.max:
        end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
        q = q.where(AuditLog.at < end)
    return q


@router.get("", response_model=list[AuditOut])
def list_audit(
    action: str | None = None,
    entity: str | None = None,
    actor_id: uuid.UUID | None = None,
    entity_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    q = _apply_filters(
        select(AuditLog).order_by(AuditLog.id.desc()),
        action,
        entity,
        actor_id,
        entity_id,
        date_from,
        date_to,
    )
    return list(db.scalars(q.limit(limit).offset(offset)))


@router.get("/security")
def security_summary(
    _: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    stamp = now()
    day_ago = stamp - timedelta(hours=24)
    week_ago = stamp - timedelta(days=7)

    active_sessions = (
        db.scalar(
            select(func.count(RefreshToken.id)).where(
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > stamp,
            )
        )
        or 0
    )
    staff_sessions = (
        db.scalar(
            select(func.count(RefreshToken.id))
            .join(User, User.id == RefreshToken.user_id)
            .where(
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > stamp,
                User.role.in_(STAFF_ROLES),
            )
        )
        or 0
    )
    events_24h = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.at >= day_ago)) or 0
    events_7d = db.scalar(select(func.count(AuditLog.id)).where(AuditLog.at >= week_ago)) or 0
    device_revocations_7d = (
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.at >= week_ago, AuditLog.action == "device.revoked"
            )
        )
        or 0
    )
    disabled_staff = (
        db.scalar(select(func.count(User.id)).where(User.role.in_(STAFF_ROLES), User.status == "disabled"))
        or 0
    )
    pending_device_requests = (
        db.scalar(
            select(func.count(DeviceChangeRequest.id))
            .join(Student, Student.user_id == DeviceChangeRequest.student_id)
            .where(
                DeviceChangeRequest.status == "pending",
                DeviceChangeRequest.created_at > day_ago,
                Student.left_on.is_(None),
            )
        )
        or 0
    )
    pending_email_changes = (
        db.scalar(select(func.count(EmailChange.user_id)).where(EmailChange.expires > stamp)) or 0
    )
    active_rate_limits = (
        db.scalar(select(func.count(AuthLimit.key)).where(AuthLimit.started > stamp - timedelta(minutes=15)))
        or 0
    )
    top_rows = db.execute(
        select(AuditLog.action, func.count(AuditLog.id).label("count"))
        .where(AuditLog.at >= week_ago)
        .group_by(AuditLog.action)
        .order_by(func.count(AuditLog.id).desc())
        .limit(6)
    ).all()
    return {
        "as_of": stamp,
        "active_sessions": active_sessions,
        "staff_sessions": staff_sessions,
        "student_sessions": max(0, active_sessions - staff_sessions),
        "events_24h": events_24h,
        "events_7d": events_7d,
        "device_revocations_7d": device_revocations_7d,
        "disabled_staff": disabled_staff,
        "pending_device_requests": pending_device_requests,
        "pending_email_changes": pending_email_changes,
        "active_rate_limits": active_rate_limits,
        "top_actions_7d": [{"action": a, "count": c} for a, c in top_rows],
    }


@router.get("/search")
def search_audit(
    action: str | None = None,
    entity: str | None = None,
    actor_id: uuid.UUID | None = None,
    entity_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    base = (
        select(
            AuditLog.id,
            AuditLog.actor_id,
            User.name.label("actor_name"),
            User.role.label("actor_role"),
            AuditLog.action,
            AuditLog.entity,
            AuditLog.entity_id,
            AuditLog.before,
            AuditLog.after,
            AuditLog.ip,
            AuditLog.at,
        )
        .select_from(AuditLog)
        .outerjoin(User, User.id == AuditLog.actor_id)
    )
    filtered = _apply_filters(base, action, entity, actor_id, entity_id, date_from, date_to)
    total = db.scalar(select(func.count()).select_from(filtered.subquery())) or 0
    rows = db.execute(filtered.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).mappings()
    return {"total": total, "items": [dict(r) for r in rows]}


@router.get("/export")
def export_audit_csv(
    action: str | None = None,
    entity: str | None = None,
    actor_id: uuid.UUID | None = None,
    entity_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    _: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    base = (
        select(
            AuditLog.id,
            AuditLog.at,
            AuditLog.action,
            User.name.label("actor_name"),
            AuditLog.actor_id,
            AuditLog.entity,
            AuditLog.entity_id,
            AuditLog.ip,
        )
        .select_from(AuditLog)
        .outerjoin(User, User.id == AuditLog.actor_id)
    )
    filtered = _apply_filters(base, action, entity, actor_id, entity_id, date_from, date_to)
    rows = db.execute(filtered.order_by(AuditLog.id.desc()).limit(5001)).all()
    if len(rows) > 5000:
        raise err(400, "EXPORT_LIMIT", "More than 5,000 events. Narrow the filters before exporting.")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "at", "action", "actor_name", "actor_id", "entity", "entity_id", "ip"])
    for r in rows:
        writer.writerow([_safe_csv(v) for v in r])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="audit_log.csv"'},
    )
