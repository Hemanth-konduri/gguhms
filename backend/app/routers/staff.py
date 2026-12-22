"""Wardens, chief wardens and admins. Managed by the super admin only."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, undefer

from ..db import get_db
from ..deps import audit, err, require_roles
from ..lifecycle import invalidate, lock_user
from ..models import (
    STAFF_ROLES,
    AuditLog,
    Block,
    ChiefCategory,
    Coverage,
    Hostel,
    RefreshToken,
    User,
    WardenBlock,
    WardenHostel,
    now,
)
from ..schemas import PermissionRow, StaffActivityEntry, StaffActivityOut, StaffIn, StaffOut, StaffPatch
from ..security import hash_password
from .coverage import cancel_related

MANAGED_ROLES = (*STAFF_ROLES, "gate_security")
router = APIRouter(prefix="/staff", tags=["staff"])

PERMISSIONS_MATRIX = [
    PermissionRow(
        area="Identity reviews",
        super_admin="Review requests and record consent withdrawals",
        chief_warden="View reviews and consent in assigned categories",
        warden="Review requests and record withdrawals in assigned areas",
    ),
    PermissionRow(
        area="Roll calls & room rounds",
        super_admin="Schedule, mark, finalize and correct attendance",
        chief_warden="Read rosters and rounds in assigned categories",
        warden="Schedule, mark and finalize in assigned areas. No changes after finalization",
    ),
    PermissionRow(
        area="Attendance reports",
        super_admin="View and export across all hostels",
        chief_warden="View and export in assigned categories",
        warden="View and export in assigned areas",
    ),
    PermissionRow(
        area="Attendance corrections",
        super_admin="Review student requests and amend finalized records",
        chief_warden="No access",
        warden="No access",
    ),
    PermissionRow(
        area="Absentee email settings",
        super_admin="Configure recipients, guardian contacts and delivery timing",
        chief_warden="No access",
        warden="No access",
    ),
    PermissionRow(
        area="Temporary coverage",
        super_admin="Schedule, cancel and review coverage",
        chief_warden="No access",
        warden="Use assigned area during the approved period only",
    ),
    PermissionRow(
        area="Hostels",
        super_admin="Full access (create, edit, activate/deactivate)",
        chief_warden="Read assigned categories only",
        warden="View assigned hostels or blocks",
    ),
    PermissionRow(
        area="Rooms & beds",
        super_admin="Configure rooms, beds, capacity & assign/move",
        chief_warden="Read-only occupancy & reports",
        warden="Assign & move students within assigned hostels or blocks",
    ),
    PermissionRow(
        area="Students",
        super_admin="Full access, import, transfer, email change & exit",
        chief_warden="Read profiles in assigned categories",
        warden="Manage, import & exit students within assigned hostels or blocks",
    ),
    PermissionRow(
        area="Phones & requests",
        super_admin="Directory, approve/reject changes & unlink",
        chief_warden="View pending phone change requests",
        warden="Approve/reject & unlink within assigned hostels or blocks",
    ),
    PermissionRow(
        area="Staff & permissions",
        super_admin="Create, edit roles/hostels, reset passwords, revoke sessions",
        chief_warden="No access",
        warden="No access",
    ),
    PermissionRow(
        area="Location rules",
        super_admin="Approve, suspend and review hostel or block rules",
        chief_warden="Read rules in assigned categories",
        warden="Read rules for assigned areas only",
    ),
    PermissionRow(
        area="Pilot survey",
        super_admin="View, analyze, export & delete samples",
        chief_warden="View, analyze & export",
        warden="Whole-hostel assignments only",
    ),
    PermissionRow(
        area="Audit log & overview",
        super_admin="Full university overview & audit log",
        chief_warden="Scoped overview only",
        warden="Scoped overview only",
    ),
]


def _out(db: Session, u: User) -> StaffOut:
    stamp = now()
    grants = assignments(db, u)
    names = db.execute(
        select(Hostel.name, Block.name)
        .join(Block, Block.hostel_id == Hostel.id)
        .where(Block.id.in_(grants["block_ids"]))
        .order_by(Hostel.name, Block.name)
    )
    sessions = (
        db.scalar(
            select(func.count(RefreshToken.id)).where(
                RefreshToken.user_id == u.id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > stamp,
            )
        )
        or 0
    )
    last_activity = db.scalar(select(func.max(AuditLog.at)).where(AuditLog.actor_id == u.id))
    return StaffOut(
        id=u.id,
        name=u.name,
        email=u.email,
        phone=u.phone,
        role=u.role,
        status=u.status,
        **grants,
        access_revision=u.access_revision,
        block_names=[f"{h} / {b}" for h, b in names],
        created_at=u.created_at,
        active_sessions=sessions,
        last_activity_at=last_activity,
    )


def assignments(db, user):
    return {
        "hostel_ids": list(
            db.scalars(select(WardenHostel.hostel_id).where(WardenHostel.warden_id == user.id))
        ),
        "block_ids": list(db.scalars(select(WardenBlock.block_id).where(WardenBlock.warden_id == user.id))),
        "categories": list(
            db.scalars(
                select(ChiefCategory.category)
                .where(ChiefCategory.chief_id == user.id)
                .order_by(ChiefCategory.category)
            )
        ),
    }


def logged_access(grants):
    return {k: sorted(str(v) for v in values) for k, values in grants.items()}


def set_access(db, user, hostel_ids, block_ids, categories):
    if any(len(items) != len(set(items)) for items in (hostel_ids, block_ids, categories)):
        raise err(400, "DUPLICATE_SCOPE", "Select each assignment once.")
    if (user.role != "warden" and (hostel_ids or block_ids)) or (user.role != "chief_warden" and categories):
        raise err(400, "INVALID_SCOPE", "Assignments do not match the selected role.")
    if user.role == "chief_warden" and not categories:
        raise err(400, "CATEGORY_REQUIRED", "Choose Boys, Girls or both for the Chief Warden.")
    found = set(db.scalars(select(Hostel.id).where(Hostel.id.in_(hostel_ids), Hostel.active)))
    if found != set(hostel_ids):
        raise err(400, "HOSTEL_UNKNOWN", "Choose active hostels only.")
    parents = list(
        db.scalars(
            select(Block.hostel_id)
            .join(Hostel, Hostel.id == Block.hostel_id)
            .where(Block.id.in_(block_ids), Block.active, Hostel.active)
        )
    )
    if len(parents) != len(block_ids):
        raise err(400, "BLOCK_UNKNOWN", "Choose active blocks in active hostels.")
    if found.intersection(parents):
        raise err(400, "OVERLAP", "Choose the whole hostel or its individual blocks.")
    db.execute(delete(WardenHostel).where(WardenHostel.warden_id == user.id))
    db.execute(delete(WardenBlock).where(WardenBlock.warden_id == user.id))
    db.execute(delete(ChiefCategory).where(ChiefCategory.chief_id == user.id))
    db.add_all(WardenHostel(warden_id=user.id, hostel_id=hid) for hid in found)
    db.add_all(WardenBlock(warden_id=user.id, block_id=bid) for bid in block_ids)
    db.add_all(ChiefCategory(chief_id=user.id, category=c) for c in categories)
    db.flush()


def _ensure_other_active_admin(db: Session, excluding_id: uuid.UUID) -> None:
    others = (
        db.scalar(
            select(func.count(User.id)).where(
                User.role == "super_admin",
                User.status == "active",
                User.id != excluding_id,
            )
        )
        or 0
    )
    if others == 0:
        raise err(400, "LAST_SUPER_ADMIN", "At least one active super admin is required.")


@router.get("", response_model=list[StaffOut])
def list_staff(_: User = Depends(require_roles("super_admin")), db: Session = Depends(get_db)):
    # Read the version before any assignment rows. An intervening update
    # must leave this form stale rather than pairing old grants with a new version.
    users = db.scalars(
        select(User)
        .options(undefer(User.access_revision))
        .where(User.role.in_(MANAGED_ROLES))
        .order_by(User.name)
    )
    return [_out(db, u) for u in users]


@router.get("/block-options")
def block_options(_: User = Depends(require_roles("super_admin")), db: Session = Depends(get_db)):
    return [
        dict(row)
        for row in db.execute(
            select(Block.id, Block.hostel_id, Block.name, Block.code, Block.active).order_by(Block.name)
        ).mappings()
    ]


@router.get("/permissions", response_model=list[PermissionRow])
def get_permissions(_: User = Depends(require_roles("super_admin"))):
    return PERMISSIONS_MATRIX


@router.post("", response_model=StaffOut, status_code=201)
def create_staff(
    body: StaffIn,
    request: Request,
    actor: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    email = body.email.lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise err(409, "EMAIL_EXISTS", "This email is already in use.")
    user = User(
        role=body.role,
        name=body.name.strip(),
        email=email,
        phone=body.phone,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()
    set_access(db, user, body.hostel_ids, body.block_ids, body.categories)
    audit(
        db,
        request,
        actor,
        "staff.created",
        "user",
        user.id,
        after={"role": user.role, **logged_access(assignments(db, user))},
    )
    db.commit()
    return _out(db, user)


@router.patch("/{user_id}", response_model=StaffOut)
def update_staff(
    user_id: uuid.UUID,
    body: StaffPatch,
    request: Request,
    actor: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    # Lock both accounts in a consistent order before checking authority. Concurrent
    # changes by two admins must not let them disable or demote one another.
    locked = {uid: lock_user(db, uid) for uid in sorted({actor.id, user_id})}
    if actor.role != "super_admin" or actor.status != "active":
        raise err(403, "FORBIDDEN", "Administrator access is no longer active.")
    user = locked[user_id]
    if user is None or user.role not in MANAGED_ROLES:
        raise err(404, "NOT_FOUND", "Staff member not found.")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status") == "disabled" and user.id == actor.id:
        raise err(400, "CANNOT_DISABLE_SELF", "You cannot disable your own account.")
    if "role" in changes and changes["role"] is not None and changes["role"] != user.role:
        if user.id == actor.id:
            raise err(400, "CANNOT_CHANGE_SELF_ROLE", "You cannot change your own role.")
        if user.role == "super_admin":
            _ensure_other_active_admin(db, user.id)
    if changes.get("status") == "disabled" and user.role == "super_admin":
        _ensure_other_active_admin(db, user.id)
    before = {"name": user.name, "phone": user.phone, "role": user.role, "status": user.status}
    keys = {"role", "hostel_ids", "block_ids", "categories"}
    changing = bool(keys & changes.keys())
    if changing:
        if changes.get("access_revision") != user.access_revision:
            raise err(409, "STALE_ACCESS", "Staff access has changed. Refresh before saving.")
        if any(changes[k] is None for k in keys & changes.keys()):
            raise err(422, "INVALID_SCOPE", "Use an explicit list to change assignments.")
        prior = assignments(db, user)
        before.update(logged_access(prior))
        role_changed = changes.get("role", user.role) != user.role
        grants = {k: changes.get(k, [] if role_changed else old) for k, old in prior.items()}
    for key in ("name", "phone", "role", "status"):
        if key in changes and (key == "phone" or changes[key] is not None):
            setattr(user, key, changes[key])
    if changes.get("password"):
        user.password_hash = hash_password(changes["password"])
    if changing:
        set_access(db, user, **grants)
        user.access_revision += 1
    if changing or changes.get("status") == "disabled":
        cancel_related(
            db,
            request,
            actor,
            or_(Coverage.warden_id == user.id, Coverage.regular_id == user.id),
            "Staff role, status or assignments changed",
        )
    if changing or changes.keys() & {"status", "password"}:
        invalidate(db, user.id)
    logged = {
        k: v
        for k, v in changes.items()
        if k not in ("password", "hostel_ids", "block_ids", "categories", "access_revision")
    }
    if changing:
        logged.update(logged_access(grants))
        logged["access_revision"] = user.access_revision
    if changes.get("password"):
        logged["password_changed"] = True
    audit(db, request, actor, "staff.updated", "user", user.id, before=before, after=logged)
    db.commit()
    return _out(db, user)


@router.post("/{user_id}/sessions/revoke")
def revoke_staff_sessions(
    user_id: uuid.UUID,
    request: Request,
    actor: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    """Force-sign out a staff member across all devices."""
    user = lock_user(db, user_id)
    if user is None or user.role not in MANAGED_ROLES:
        raise err(404, "NOT_FOUND", "Staff member not found.")
    invalidate(db, user.id)
    audit(db, request, actor, "staff.sessions_revoked", "user", user.id)
    db.commit()
    return {"revoked": True}


@router.get("/{user_id}/activity", response_model=StaffActivityOut)
def get_staff_activity(
    user_id: uuid.UUID,
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    """Recent actions performed by or targeting this staff member."""
    target = db.get(User, user_id)
    if target is None or target.role not in MANAGED_ROLES:
        raise err(404, "NOT_FOUND", "Staff member not found.")
    query = (
        select(
            AuditLog.id,
            AuditLog.action,
            AuditLog.entity,
            AuditLog.entity_id,
            User.name.label("actor_name"),
            AuditLog.at,
        )
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(
            or_(
                AuditLog.actor_id == user_id,
                (AuditLog.entity == "user") & (AuditLog.entity_id == str(user_id)),
            )
        )
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(query.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).mappings()
    return StaffActivityOut(
        total=total,
        items=[StaffActivityEntry(**dict(row)) for row in rows],
    )
