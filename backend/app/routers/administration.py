"""Minimal, read-only projections for university-wide administration."""

import time as _time
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from .. import coverage_policy, housing
from ..config import settings
from ..db import get_db
from ..deps import require_roles
from ..models import (
    STAFF_ROLES,
    Allocation,
    AuditLog,
    Block,
    BlockLocationRule,
    Coverage,
    CoverageCancellation,
    Device,
    DeviceChangeRequest,
    Floor,
    Hostel,
    RefreshToken,
    Room,
    Student,
    SurveySample,
    User,
    WardenBlock,
    WardenHostel,
    now,
)
from ..readiness import REVISION

router = APIRouter(
    prefix="/administration", tags=["administration"], dependencies=[Depends(require_roles("super_admin"))]
)


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    stamp = now()
    wardens = select(User.id).where(User.status == "active", User.role == "warden")
    current = (
        select(Coverage.hostel_id, Coverage.block)
        .where(Coverage.warden_id.in_(wardens), coverage_policy.active_at(stamp))
        .subquery()
    )
    covered = (
        select(WardenHostel.hostel_id)
        .where(WardenHostel.warden_id.in_(wardens))
        .union(select(current.c.hostel_id).where(current.c.block.is_(None)))
    )
    granted = (
        select(WardenBlock.block_id)
        .where(WardenBlock.warden_id.in_(wardens))
        .union(
            select(Block.id).join(
                current, (Block.hostel_id == current.c.hostel_id) & (Block.code == current.c.block)
            )
        )
    )
    has_blocks = select(Block.id).where(Block.hostel_id == Hostel.id, Block.active).exists()
    gaps = select(Hostel.code).where(Hostel.active, Hostel.id.not_in(covered), ~has_blocks)
    missing = (
        select(Hostel.code + " / " + Block.code)
        .join(Block, Block.hostel_id == Hostel.id)
        .where(Hostel.active, Block.active, Hostel.id.not_in(covered), Block.id.not_in(granted))
    )
    sessions = select(func.count(RefreshToken.id)).where(
        RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > stamp
    )
    activity = (
        select(AuditLog.id, AuditLog.action, AuditLog.at, User.name.label("actor"))
        .outerjoin(User, User.id == AuditLog.actor_id)
        .order_by(AuditLog.id.desc())
        .limit(5)
    )
    active_ids = list(
        db.scalars(select(Hostel.id).where(Hostel.active).order_by(Hostel.id).with_for_update(read=True))
    )
    rooms_enabled = housing.installed(db)
    boys_hostels = (
        db.scalar(select(func.count(Hostel.id)).where(Hostel.active, Hostel.category == "boys")) or 0
    )
    girls_hostels = (
        db.scalar(select(func.count(Hostel.id)).where(Hostel.active, Hostel.category == "girls")) or 0
    )
    blocks_active = (
        db.scalar(select(func.count(Block.id)).where(Block.active, Block.hostel_id.in_(active_ids))) or 0
    )
    floors_active = (
        db.scalar(select(func.count(Floor.id)).where(Floor.active, Floor.hostel_id.in_(active_ids))) or 0
    )
    rooms_total = (
        db.scalar(select(func.count(Room.id)).where(Room.hostel_id.in_(active_ids))) if rooms_enabled else 0
    )
    capacity_total = (
        (db.scalar(select(func.sum(Room.capacity)).where(Room.hostel_id.in_(active_ids))) or 0)
        if rooms_enabled
        else 0
    )
    occupied_beds = (
        db.scalar(select(func.count(Allocation.student_id)).where(Allocation.hostel_id.in_(active_ids)))
        if rooms_enabled
        else 0
    )
    has_bed = select(Allocation.student_id).where(Allocation.student_id == Student.user_id).exists()
    unassigned_students = (
        db.scalar(
            select(func.count(Student.user_id)).where(
                Student.left_on.is_(None), Student.hostel_id.in_(active_ids), ~has_bed
            )
        )
        or 0
        if rooms_enabled
        else 0
    )
    cancelled = select(CoverageCancellation.coverage_id)
    active_coverage = (
        db.scalar(
            select(func.count(Coverage.id)).where(
                coverage_policy.active_at(stamp),
            )
        )
        or 0
    )
    scheduled_coverage = (
        db.scalar(
            select(func.count(Coverage.id)).where(
                Coverage.id.not_in(cancelled),
                Coverage.starts_at > stamp,
            )
        )
        or 0
    )
    latest_block_rule = (
        select(
            BlockLocationRule.block_id,
            BlockLocationRule.enabled,
        )
        .ext(distinct_on(BlockLocationRule.block_id))
        .order_by(BlockLocationRule.block_id, BlockLocationRule.version.desc())
        .subquery()
    )
    location_ready_blocks = (
        db.scalar(
            select(func.count(Block.id))
            .join(latest_block_rule, latest_block_rule.c.block_id == Block.id)
            .where(Block.active, Block.hostel_id.in_(active_ids), latest_block_rule.c.enabled.is_(True))
        )
        or 0
    )
    return {
        "as_of": stamp,
        "wardens": db.scalar(select(func.count()).select_from(wardens.subquery())),
        "unassigned": sorted(db.scalars(gaps.union_all(missing))),
        "sessions": db.scalar(sessions),
        "samples": db.scalar(select(func.count(SurveySample.id))),
        "boys_hostels": boys_hostels,
        "girls_hostels": girls_hostels,
        "blocks_active": blocks_active,
        "floors_active": floors_active,
        "rooms_total": rooms_total,
        "capacity_total": capacity_total,
        "occupied_beds": occupied_beds,
        "unassigned_students": unassigned_students,
        "active_coverage": active_coverage,
        "scheduled_coverage": scheduled_coverage,
        "location_ready_blocks": location_ready_blocks,
        "location_total_blocks": blocks_active,
        "activity": [dict(row) for row in db.execute(activity).mappings()],
    }


@router.get("/devices/summary")
def devices_summary(db: Session = Depends(get_db)):
    stamp = now()
    active_devices = db.scalar(select(func.count(Device.id)).where(Device.status == "active")) or 0
    revoked_devices = db.scalar(select(func.count(Device.id)).where(Device.status == "revoked")) or 0
    android_active = (
        db.scalar(
            select(func.count(Device.id)).where(Device.status == "active", Device.platform == "android")
        )
        or 0
    )
    ios_active = (
        db.scalar(select(func.count(Device.id)).where(Device.status == "active", Device.platform == "ios"))
        or 0
    )
    has_active = (
        select(Device.id).where(Device.student_id == Student.user_id, Device.status == "active").exists()
    )
    unlinked_students = (
        db.scalar(select(func.count(Student.user_id)).where(Student.left_on.is_(None), ~has_active)) or 0
    )
    pending_requests = (
        db.scalar(
            select(func.count(DeviceChangeRequest.id))
            .join(Student, Student.user_id == DeviceChangeRequest.student_id)
            .where(
                DeviceChangeRequest.status == "pending",
                DeviceChangeRequest.created_at > stamp - timedelta(hours=24),
                Student.left_on.is_(None),
            )
        )
        or 0
    )
    return {
        "active_devices": active_devices,
        "revoked_devices": revoked_devices,
        "android_active": android_active,
        "ios_active": ios_active,
        "unlinked_students": unlinked_students,
        "pending_requests": pending_requests,
    }


@router.get("/devices")
def devices(
    status: Literal["active", "revoked"] = "active",
    platform: Literal["android", "ios"] | None = None,
    hostel_id: uuid.UUID | None = None,
    q: str = Query("", max_length=100),
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    query = (
        select(
            Device.id,
            Device.student_id,
            Device.model,
            Device.platform,
            Device.bound_at,
            Device.revoked_at,
            User.name,
            Student.roll_number,
            Hostel.code,
        )
        .select_from(Device)
        .join(Student, Student.user_id == Device.student_id)
        .join(User, User.id == Student.user_id)
        .join(Hostel, Hostel.id == Student.hostel_id)
        .where(Device.status == status)
    )
    if platform:
        query = query.where(Device.platform == platform)
    if hostel_id:
        query = query.where(Student.hostel_id == hostel_id)
    if term := q.strip():
        query = query.where(
            or_(
                User.name.icontains(term, autoescape=True),
                Student.roll_number.icontains(term, autoescape=True),
                Device.model.icontains(term, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    ordered = query.order_by(Device.bound_at.desc(), Device.id).limit(limit).offset(offset)
    return {"total": total, "items": [dict(row) for row in db.execute(ordered).mappings()]}


@router.get("/system-health")
def system_health(db: Session = Depends(get_db)):
    """Live database health, migration status and non-secret university policy settings."""
    t0 = _time.perf_counter()
    db.execute(text("SELECT 1"))
    latency_ms = round((_time.perf_counter() - t0) * 1000, 1)

    revision = None
    version_table = db.scalar(select(func.to_regclass("public.alembic_version")))
    if version_table and db.scalar(
        text("SELECT has_column_privilege('public.alembic_version','version_num','SELECT')")
    ):
        revisions = db.scalars(text("SELECT version_num FROM public.alembic_version")).all()
        revision = revisions[0] if len(revisions) == 1 else None

    rooms_enabled = housing.installed(db)
    rooms_total = (db.scalar(select(func.count(Room.id))) or 0) if rooms_enabled else 0
    smtp_configured = settings.mail_provider in ("brevo", "gmail") or (
        settings.mail_provider == "smtp" and bool(settings.smtp_host.strip())
    )
    smtp_domain = settings.smtp_from.split("@", 1)[1] if "@" in settings.smtp_from else ""

    checks = [
        {
            "name": "Database connectivity",
            "status": "ok",
            "detail": f"PostgreSQL responded in {latency_ms} ms",
        },
        {
            "name": "Application database schema",
            "status": "ok" if rooms_enabled and revision == REVISION else "warn",
            "detail": f"Expected {REVISION}, found {revision or 'unknown'}. "
            + ("Room assignments available." if rooms_enabled else "Room assignments unavailable."),
        },
        {
            "name": "Environment mode",
            "status": "warn" if settings.dev_mode else "ok",
            "detail": (
                f"{settings.environment} (DEV_MODE enabled — OTPs returned in API)"
                if settings.dev_mode
                else f"{settings.environment} (DEV_MODE disabled)"
            ),
        },
        {
            "name": "Email / SMTP delivery",
            "status": "ok" if smtp_configured else "warn",
            "detail": (
                f"Configured (sender domain: {smtp_domain})" if smtp_configured else "Delivery unavailable"
            ),
        },
        {
            "name": "OTP & session policy",
            "status": "ok",
            "detail": (
                f"{settings.otp_ttl_seconds}s OTP TTL · {settings.otp_max_attempts} max attempts · "
                f"{settings.access_minutes}m access / {settings.refresh_days}d refresh"
            ),
        },
    ]

    return {
        "status": "ok" if all(check["status"] == "ok" for check in checks) else "warn",
        "checked_at": now(),
        "api_version": "0.2.0",
        "db_latency_ms": latency_ms,
        "schema_revision": revision,
        "rooms_enabled": rooms_enabled,
        "checks": checks,
        "settings": {
            "university_name": "Godavari Global University",
            "environment": settings.environment,
            "dev_mode": settings.dev_mode,
            "smtp_configured": smtp_configured,
            "smtp_from_domain": smtp_domain,
            "cors_origins_count": len(settings.cors_origins),
            "access_token_minutes": settings.access_minutes,
            "refresh_token_days": settings.refresh_days,
            "otp_ttl_seconds": settings.otp_ttl_seconds,
            "otp_max_attempts": settings.otp_max_attempts,
            "otp_max_requests_per_15min": settings.otp_max_requests_per_15min,
        },
        "counts": {
            "hostels_total": db.scalar(select(func.count(Hostel.id))) or 0,
            "hostels_active": db.scalar(select(func.count(Hostel.id)).where(Hostel.active)) or 0,
            "rooms_total": rooms_total,
            "students_active": db.scalar(select(func.count(Student.user_id)).where(Student.left_on.is_(None)))
            or 0,
            "students_exited": db.scalar(
                select(func.count(Student.user_id)).where(Student.left_on.is_not(None))
            )
            or 0,
            "staff_active": db.scalar(
                select(func.count(User.id)).where(User.role.in_(STAFF_ROLES), User.status == "active")
            )
            or 0,
            "audit_entries": db.scalar(select(func.count(AuditLog.id))) or 0,
            "survey_samples": db.scalar(select(func.count(SurveySample.id))) or 0,
        },
    }


@router.get("/search")
def global_search(
    q: str = Query(..., min_length=1, max_length=100),
    db: Session = Depends(get_db),
):
    """Cross-entity search for super admins (up to 5 matches per category)."""
    term = q.strip()
    if not term:
        return {"students": [], "hostels": [], "staff": [], "devices": []}

    students = [
        dict(row)
        for row in db.execute(
            select(
                Student.user_id.label("id"),
                User.name,
                Student.roll_number,
                Hostel.code.label("hostel_code"),
                Student.left_on,
            )
            .join(User, User.id == Student.user_id)
            .join(Hostel, Hostel.id == Student.hostel_id)
            .where(
                or_(
                    User.name.icontains(term, autoescape=True),
                    Student.roll_number.icontains(term, autoescape=True),
                    Student.room.icontains(term, autoescape=True),
                )
            )
            .order_by(Student.roll_number)
            .limit(5)
        ).mappings()
    ]
    hostels = [
        dict(row)
        for row in db.execute(
            select(Hostel.id, Hostel.name, Hostel.code, Hostel.active)
            .where(
                or_(
                    Hostel.name.icontains(term, autoescape=True),
                    Hostel.code.icontains(term, autoescape=True),
                )
            )
            .order_by(Hostel.name)
            .limit(5)
        ).mappings()
    ]
    staff = [
        dict(row)
        for row in db.execute(
            select(User.id, User.name, User.email, User.role, User.status)
            .where(
                User.role.in_(STAFF_ROLES),
                or_(
                    User.name.icontains(term, autoescape=True),
                    User.email.icontains(term, autoescape=True),
                ),
            )
            .order_by(User.name)
            .limit(5)
        ).mappings()
    ]
    devices = [
        dict(row)
        for row in db.execute(
            select(
                Device.id,
                Device.student_id,
                User.name.label("student_name"),
                Student.roll_number,
                Device.model,
                Device.platform,
                Device.status,
            )
            .select_from(Device)
            .join(Student, Student.user_id == Device.student_id)
            .join(User, User.id == Student.user_id)
            .where(
                or_(
                    Device.model.icontains(term, autoescape=True),
                    Student.roll_number.icontains(term, autoescape=True),
                    User.name.icontains(term, autoescape=True),
                )
            )
            .order_by(Device.bound_at.desc())
            .limit(5)
        ).mappings()
    ]
    return {"students": students, "hostels": hostels, "staff": staff, "devices": devices}
