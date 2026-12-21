"""Phase 2 location checks. No attendance side effects or stored GPS traces."""

import json
import math
import re
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import audit, bearer, check_hostel_access, current_user, err, require_roles, scope
from ..geo import signed_edge_distance, to_xy
from ..lifecycle import lock_user, throttle
from ..models import (
    STAFF_ROLES,
    Block,
    BlockLocationRule,
    Device,
    Hostel,
    LocationChallenge,
    LocationRule,
    User,
    now,
)
from ..security import verify_device_signature

router = APIRouter(prefix="/location", tags=["location"])
student = require_roles("student")
admin = require_roles("super_admin")
staff = require_roles(*STAFF_ROLES)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Point(Strict):
    lat: float = Field(ge=-85, le=85, strict=True)
    lng: float = Field(ge=-180, le=180, strict=True)


def valid_ap(ap):
    return bool(
        ap
        and re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", ap)
        and not int(ap[:2], 16) & 1
        and ap not in ("00:00:00:00:00:00", "02:00:00:00:00:00")
    )


class Policy(Strict):
    expected_version: int = Field(ge=0, strict=True)
    polygon: list[Point] = Field(min_length=3, max_length=64)
    bssids: list[str] = Field(min_length=1, max_length=128)
    max_accuracy_m: int = Field(ge=1, le=50, strict=True)
    max_age_s: int = Field(ge=5, le=60, strict=True)

    @field_validator("bssids")
    @classmethod
    def normalize(cls, values):
        aps = [v.strip().lower() for v in values]
        if any(not valid_ap(a) for a in aps) or len(set(aps)) != len(aps):
            raise ValueError("Invalid or duplicate access point")
        return sorted(aps)


class Fix(Strict):
    nonce: uuid.UUID
    lat_e7: int = Field(ge=-900000000, le=900000000, strict=True)
    lng_e7: int = Field(ge=-1800000000, le=1800000000, strict=True)
    accuracy_mm: int = Field(ge=1, le=100000000, strict=True)
    timestamp_ms: int = Field(ge=1, le=9999999999999, strict=True)
    mock: StrictBool
    bssid: str | None = Field(max_length=17, pattern=r"^(?:[a-f0-9]{2}:){5}[a-f0-9]{2}$")
    signature: str = Field(max_length=256)

    def message(self, purpose="location-v1"):
        return (
            f"{purpose}|{self.nonce}|{self.lat_e7}|{self.lng_e7}|{self.accuracy_mm}|"
            f"{self.timestamp_ms}|{int(self.mock)}|{self.bssid or '-'}"
        ).encode()


def points(poly):
    return [(p["lat"], p["lng"]) for p in poly]


def segments(poly):
    return list(zip(poly, poly[1:] + poly[:1], strict=True))


def crosses(e, f):
    a, b = e
    c, d = f

    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    return (
        all(max(min(a[i], b[i]), min(c[i], d[i])) <= min(max(a[i], b[i]), max(c[i], d[i])) for i in (0, 1))
        and side(a, b, c) * side(a, b, d) <= 0
        and side(c, d, a) * side(c, d, b) <= 0
    )


def validate_shape(poly):
    xy = [to_xy(p, poly[0]) for p in poly]
    edges = segments(xy)
    area = abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in edges)) / 2
    invalid = (
        len(set(poly)) != len(poly)
        or area < 4
        or any(math.hypot(*p) > 2000 for p in xy)
        or any(math.dist(a, b) < 0.25 for a, b in edges)
        or any(
            crosses(e, f)
            for i, e in enumerate(edges)
            for j, f in enumerate(edges)
            if 1 < j - i < len(edges) - 1
        )
    )
    if invalid:
        raise err(422, "POLYGON", "Use distinct, ordered corners around one building without crossing edges.")


def geojson(poly):
    return json.dumps({"type": "Polygon", "coordinates": [[[lng, lat] for lat, lng in poly + [poly[0]]]]})


def spatial(db):
    enabled = db.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='postgis')"))
    if not enabled and settings.environment == "production":
        raise err(503, "POSTGIS_REQUIRED", "Location verification requires PostGIS.")
    return enabled


def distance(db, p, polygon):
    if not spatial(db):
        return signed_edge_distance(p, polygon)
    return db.scalar(
        text("""
        WITH g AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(:shape),4326) AS area,
        ST_SetSRID(ST_MakePoint(:lng,:lat),4326) AS fix)
        SELECT (CASE WHEN ST_Covers(area,fix) THEN 1 ELSE -1 END)
          * ST_Distance(ST_Boundary(area)::geography,fix::geography) FROM g
    """),
        {"shape": geojson(polygon), "lat": p[0], "lng": p[1]},
    )


def policy_query(hid, block_id):
    if block_id is None:
        return select(LocationRule).where(LocationRule.hostel_id == hid).order_by(LocationRule.version.desc())
    return (
        select(BlockLocationRule)
        .where(BlockLocationRule.block_id == block_id)
        .order_by(BlockLocationRule.version.desc())
    )


def target(db, hid, block_id):
    block = db.get(Block, block_id)
    if not block or block.hostel_id != hid:
        raise err(404, "BLOCK_UNKNOWN", "Block not found in this hostel.")
    return block


def has_blocks(db, hid):
    return db.scalar(select(Block.id).where(Block.hostel_id == hid).limit(1)) is not None


def latest(db, hid, block_id=None):
    return db.scalar(policy_query(hid, block_id).limit(1))


def output(r):
    return {
        "version": r.version,
        "enabled": r.enabled,
        "polygon": r.polygon,
        "bssids": r.bssids,
        "max_accuracy_m": r.max_accuracy_m,
        "max_age_s": r.max_age_s,
        "approved_at": r.approved_at,
    }


@router.get("/rules/{hid}")
def rules(
    hid: uuid.UUID,
    block_id: uuid.UUID | None = None,
    user: User = Depends(staff),
    db: Session = Depends(get_db),
):
    if block_id is None:
        check_hostel_access(user, db, hid)
    else:
        access = scope(user, db)
        if not access.full(hid) and hid not in access.visible():
            raise err(403, "FORBIDDEN_BLOCK", "This area is outside your assignment.")
        access.check(hid, target(db, hid, block_id).code)
    if not db.get(Hostel, hid):
        raise err(404, "HOSTEL_UNKNOWN", "Hostel not found.")
    rows = db.scalars(policy_query(hid, block_id).limit(10))
    return {"versions": [output(r) for r in rows], "engine": "PostGIS" if spatial(db) else "Local pilot"}


def publish(db, hid, block_id, version, body, request, user):
    # Serialize scope changes and competing policy approvals.
    actor = lock_user(db, user.id)
    if not actor or actor.role != "super_admin" or actor.status != "active":
        raise err(403, "FORBIDDEN", "Administrator access is no longer active.")
    db.execute(text("SELECT pg_advisory_xact_lock(47832025)"))
    h = db.get(Hostel, hid, with_for_update=True)
    if not h or (body and not h.active):
        raise err(409, "HOSTEL_INACTIVE", "Select an active hostel.")
    block = target(db, hid, block_id) if block_id else None
    if body and ((block and not block.active) or (not block and has_blocks(db, hid))):
        raise err(409, "BLOCK_REQUIRED", "Select an active block to publish its location policy.")
    old = latest(db, hid, block_id)
    if version != (old.version if old else 0):
        raise err(409, "RULE_CHANGED", "Policy changed. Reload before publishing.")
    if body:
        values = body.model_dump(exclude={"expected_version"})
        poly = points(values["polygon"])
        validate_shape(poly)
        if spatial(db) and not db.scalar(
            text("SELECT ST_IsValid(ST_GeomFromGeoJSON(:g))"), {"g": geojson(poly)}
        ):
            raise err(422, "POLYGON", "Invalid building boundary.")
        others = db.scalars(
            select(LocationRule)
            .where(LocationRule.hostel_id != hid)
            .ext(distinct_on(LocationRule.hostel_id))
            .order_by(LocationRule.hostel_id, LocationRule.version.desc())
        )
        block_policies = db.scalars(
            select(BlockLocationRule)
            .where(BlockLocationRule.block_id.is_distinct_from(block_id))
            .ext(distinct_on(BlockLocationRule.block_id))
            .order_by(BlockLocationRule.block_id, BlockLocationRule.version.desc())
        )
        for other in [*others, *block_policies]:
            if not other.enabled:
                continue
            if set(body.bssids).intersection(other.bssids):
                raise err(409, "SHARED_AP", "An access point already belongs to another location policy.")
            adjacent = points(other.polygon)
            if (
                signed_edge_distance(poly[0], adjacent) >= 0
                or signed_edge_distance(adjacent[0], poly) >= 0
                or any(crosses(e, f) for e in segments(poly) for f in segments(adjacent))
            ):
                raise err(
                    409, "OVERLAP", "Boundaries must not overlap or touch another active location policy."
                )
    else:
        if not old or not old.enabled:
            raise err(409, "NOT_ACTIVE", "No active policy.")
        values = {k: getattr(old, k) for k in ("polygon", "bssids", "max_accuracy_m", "max_age_s")}
    values.update(version=version + 1, approved_by=user.id, enabled=bool(body))
    rule = BlockLocationRule(block_id=block_id, **values) if block else LocationRule(hostel_id=hid, **values)
    db.add(rule)
    audit(
        db,
        request,
        user,
        "location.approved" if body else "location.suspended",
        "hostel",
        hid,
        after={
            "version": rule.version,
            "block_id": str(block_id) if block else None,
            "access_points": len(rule.bssids),
            "corners": len(rule.polygon),
        },
    )
    db.commit()
    return output(rule)


@router.post("/rules/{hid}", status_code=201)
def approve(
    hid: uuid.UUID,
    body: Policy,
    request: Request,
    block_id: uuid.UUID | None = None,
    user: User = Depends(admin),
    db: Session = Depends(get_db),
):
    return publish(db, hid, block_id, body.expected_version, body, request, user)


@router.post("/rules/{hid}/suspend")
def suspend(
    hid: uuid.UUID,
    version: int,
    request: Request,
    block_id: uuid.UUID | None = None,
    user: User = Depends(admin),
    db: Session = Depends(get_db),
):
    return publish(db, hid, block_id, version, None, request, user)


def context(db, request, user, creds, action):
    throttle(db, request, action, str(user.id), 30)
    db.expire_all()
    lock_user(db, user.id)
    current_user(creds, db)
    hid = user.student.hostel_id
    hostel = db.get(Hostel, hid, with_for_update={"read": True})
    block_id = None
    if has_blocks(db, hid):
        block_id = db.scalar(
            select(Block.id).where(Block.hostel_id == hid, Block.code == user.student.block, Block.active)
        )
        if block_id is None:
            raise err(409, "NOT_CONFIGURED", "Ask your Warden to confirm your block assignment.")
    rule = latest(db, hid, block_id)
    if not hostel.active or not rule or not rule.enabled:
        raise err(409, "NOT_CONFIGURED", "Location checks are unavailable for your assigned area.")
    device = db.scalar(select(Device).where(Device.student_id == user.id, Device.status == "active"))
    if not device:
        raise err(401, "DEVICE", "Sign in on your linked phone.")
    return hid, block_id, rule, device


@router.post("/challenge")
def challenge(
    request: Request,
    user: User = Depends(student),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    hid, block_id, rule, device = context(db, request, user, creds, "location-start")
    spatial(db)
    nonce = uuid.uuid4()
    stamp = now()
    db.merge(
        LocationChallenge(
            student_id=user.id,
            device_id=device.id,
            hostel_id=hid,
            block_id=block_id,
            version=rule.version,
            nonce=nonce,
            issued_at=stamp,
        )
    )
    db.commit()
    return {"nonce": nonce, "version": rule.version, "expires_at": stamp + timedelta(seconds=90)}


def evaluate(db, rule, fix, stamp, issued):
    if fix.mock:
        return "review", "MOCK_LOCATION"
    age = stamp.timestamp() * 1000 - fix.timestamp_ms
    if age < -3000 or age > rule.max_age_s * 1000 or fix.timestamp_ms < issued.timestamp() * 1000 - 3000:
        return "retry", "STALE_FIX"
    accuracy = fix.accuracy_mm / 1000
    if accuracy > rule.max_accuracy_m:
        return "retry", "LOW_ACCURACY"
    edge = distance(db, (fix.lat_e7 / 1e7, fix.lng_e7 / 1e7), points(rule.polygon))
    if edge < -accuracy:
        return "review", "OUTSIDE"
    if edge <= accuracy:
        return "review", "BOUNDARY_UNCERTAIN"
    if not valid_ap(fix.bssid):
        return "retry", "WIFI_UNAVAILABLE"
    if fix.bssid not in rule.bssids:
        return "review", "WIFI_MISMATCH"
    return "pass", "VERIFIED"


@router.post("/verify")
def verify(
    fix: Fix,
    request: Request,
    user: User = Depends(student),
    db: Session = Depends(get_db),
    creds: HTTPAuthorizationCredentials = Depends(bearer),
):
    hid, block_id, rule, device = context(db, request, user, creds, "location-check")
    token = db.get(LocationChallenge, user.id, with_for_update=True)
    stamp = now()
    if (
        not token
        or token.nonce != fix.nonce
        or token.device_id != device.id
        or token.hostel_id != hid
        or token.block_id != block_id
        or token.version != rule.version
        or stamp - token.issued_at > timedelta(seconds=90)
    ):
        raise err(409, "CHECK_EXPIRED", "Start a new location check.")
    if not verify_device_signature(device.key_alg, device.public_key, fix.message(), fix.signature):
        raise err(403, "INVALID_PROOF", "Use your linked phone.")
    db.delete(token)
    result, reason = evaluate(db, rule, fix, stamp, token.issued_at)
    response = {"result": result, "reason": reason, "version": rule.version}
    audit(
        db,
        request,
        user,
        "location.checked",
        "student",
        user.id,
        after={**response, "block_id": str(block_id)} if block_id else response,
    )
    db.commit()
    return response
