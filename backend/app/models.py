"""Phase 1 tables: people, access, hostels, devices, audit.

Boundaries, Wi-Fi, consent, face data and attendance tables are added by the
migrations of later phases.
"""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

ROLES = ("super_admin", "chief_warden", "warden", "gate_security", "student")
STAFF_ROLES = ("super_admin", "chief_warden", "warden")


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> uuid.UUID:
    return uuid.uuid4()


class RollCall(Base):
    __tablename__ = "roll_calls"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    block_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("blocks.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        Index("ix_roll_calls_block_start", "block_id", "starts_at"),
        CheckConstraint("ends_at > starts_at AND ends_at <= starts_at + interval '24 hours'"),
        CheckConstraint("opened_at IS NULL OR (opened_at >= starts_at AND opened_at < ends_at AND cancelled_at IS NULL)"),
        CheckConstraint("closed_at IS NULL OR (opened_at IS NOT NULL AND closed_at >= opened_at AND closed_at <= ends_at)"),
    )


class RollMember(Base):
    __tablename__ = "roll_members"
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roll_calls.id"), primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.user_id"), primary_key=True)
    assignment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    room: Mapped[str | None] = mapped_column(String(20))
    bed: Mapped[int | None] = mapped_column(Integer)


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"
    call_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    status: Mapped[str] = mapped_column(String(12))
    revision: Mapped[int] = mapped_column(default=1)
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(240))
    __table_args__ = (
        ForeignKeyConstraint(["call_id", "student_id"], ["roll_members.call_id", "roll_members.student_id"]),
        CheckConstraint("status IN ('present','late','leave','absent') AND revision > 0"),
    )


class AttendanceProof(Base):
    __tablename__ = "attendance_proofs"
    call_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    nonce: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True)
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"))
    version: Mapped[int] = mapped_column(Integer)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    location_ok: Mapped[bool] = mapped_column(default=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        ForeignKeyConstraint(["call_id", "student_id"], ["roll_members.call_id", "roll_members.student_id"]),
        CheckConstraint("NOT location_ok OR consumed_at IS NOT NULL"),
        CheckConstraint("(verified_at IS NULL) = (verified_by IS NULL)"),
        CheckConstraint("verified_at IS NULL OR (location_ok AND verified_at >= consumed_at)"),
    )


class User(Base):
    __tablename__ = "users"
    access_revision: Mapped[int] = mapped_column(Integer, server_default="1", deferred=True)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    role: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    password_hash: Mapped[str | None] = mapped_column(String(200))  # staff only
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | disabled
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    student: Mapped["Student | None"] = relationship(back_populates="user", uselist=False)


class Hostel(Base):
    __tablename__ = "hostels"
    __table_args__ = (CheckConstraint("category IN ('boys','girls')", name="ck_hostel_category"),)
    category: Mapped[str | None] = mapped_column(String(5))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(20), unique=True)  # short code used in Excel import
    name: Mapped[str] = mapped_column(String(120), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Block(Base):
    __tablename__ = "blocks"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    hostel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hostels.id"))
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(default=True)
    revision: Mapped[int] = mapped_column(default=1)
    __table_args__ = (
        UniqueConstraint("hostel_id", "code", name="uq_block_code"),
        Index("uq_block_name", hostel_id, func.lower(func.btrim(name)), unique=True),
        CheckConstraint("btrim(code) <> '' AND btrim(name) <> ''", name="ck_block_labels"),
        CheckConstraint("revision > 0", name="ck_block_revision"),
    )


class WardenHostel(Base):
    __tablename__ = "warden_hostels"
    warden_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    hostel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("hostels.id", ondelete="CASCADE"), primary_key=True
    )


class ChiefCategory(Base):
    __tablename__ = "chief_categories"
    chief_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    category: Mapped[str] = mapped_column(String(5), primary_key=True)
    __table_args__ = (CheckConstraint("category IN ('boys','girls')", name="ck_chief_category"),)


class WardenBlock(Base):
    __tablename__ = "warden_blocks"
    warden_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    block_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("blocks.id"), primary_key=True)


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (UniqueConstraint("user_id", "hostel_id", name="uq_student_hostel"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    roll_number: Mapped[str] = mapped_column(String(30), unique=True)
    hostel_member_id: Mapped[str | None] = mapped_column(String(30), unique=True)
    hostel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hostels.id"), index=True)
    block: Mapped[str | None] = mapped_column(String(20))
    room: Mapped[str | None] = mapped_column(String(20))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    personal_email: Mapped[str | None] = mapped_column(String(254))
    academic_year: Mapped[str | None] = mapped_column(String(20))
    department: Mapped[str | None] = mapped_column(String(80))
    branch: Mapped[str | None] = mapped_column(String(80))
    section: Mapped[str | None] = mapped_column(String(20))
    parent_name: Mapped[str | None] = mapped_column(String(120))
    parent_phone: Mapped[str | None] = mapped_column(String(20))
    # pending = not yet enrolled; biometric = face enrolled (Phase 3); manual = warden marks
    marking_mode: Mapped[str] = mapped_column(String(12), default="pending")
    joined_on: Mapped[date] = mapped_column(Date, default=date.today)
    left_on: Mapped[date | None] = mapped_column(Date)

    user: Mapped[User] = relationship(back_populates="student")


class Device(Base):
    """One active device per student. The public key verifies signed requests."""

    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.user_id", ondelete="CASCADE"), index=True
    )
    device_uid: Mapped[str] = mapped_column(String(100))
    platform: Mapped[str] = mapped_column(String(10))  # android | ios
    model: Mapped[str | None] = mapped_column(String(100))
    key_alg: Mapped[str] = mapped_column(String(10))  # ed25519 | p256
    public_key: Mapped[str] = mapped_column(Text)  # base64
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | revoked
    bound_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # the database itself guarantees a single active device per student
        Index("uq_one_active_device", "student_id", unique=True, postgresql_where=text("status = 'active'")),
    )


class DeviceChangeRequest(Base):
    __tablename__ = "device_change_requests"
    __table_args__ = (
        Index("uq_pending_device", "student_id", unique=True, postgresql_where=text("status = 'pending'")),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.user_id", ondelete="CASCADE"), index=True
    )
    device_uid: Mapped[str] = mapped_column(String(100))
    platform: Mapped[str] = mapped_column(String(10))
    model: Mapped[str | None] = mapped_column(String(100))
    key_alg: Mapped[str] = mapped_column(String(10))
    public_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(10), default="pending", index=True
    )  # pending | approved | rejected
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class OtpCode(Base):
    __tablename__ = "otp_codes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    """Append-only. The application never updates or deletes rows here."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(60))
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(String(45))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


# ---- Phase 0: pilot survey ---------------------------------------------------
SURVEY_INSIDE = ("room", "corridor", "courtyard", "terrace", "common_area")
SURVEY_OUTSIDE = ("outside_5m", "outside_10m", "outside_20m")
SURVEY_PLACES = SURVEY_INSIDE + SURVEY_OUTSIDE + ("corner",)


class SurveySample(Base):
    """One visit to one spot: a burst of GPS readings plus the Wi-Fi the phone was on."""

    __tablename__ = "survey_samples"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    hostel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hostels.id", ondelete="CASCADE"), index=True)
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    place_type: Mapped[str] = mapped_column(String(20), index=True)
    corner_no: Mapped[int | None] = mapped_column(
        Integer
    )  # for place_type "corner": order around the building
    floor: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200))
    platform: Mapped[str | None] = mapped_column(String(10))
    model: Mapped[str | None] = mapped_column(String(100))
    wifi_connected: Mapped[bool] = mapped_column(Boolean, default=False)
    wifi_ssid: Mapped[str | None] = mapped_column(String(64))
    wifi_bssid: Mapped[str | None] = mapped_column(String(17))
    readings: Mapped[list] = mapped_column(JSONB)  # [{lat, lng, accuracy_m, is_mock, taken_at}]
    lat: Mapped[float | None] = mapped_column(Float)  # median of the readings
    lng: Mapped[float | None] = mapped_column(Float)
    median_accuracy_m: Mapped[float | None] = mapped_column(Float)
    worst_accuracy_m: Mapped[float | None] = mapped_column(Float)
    first_fix_ms: Mapped[int | None] = mapped_column(
        Integer
    )  # how long the phone took to get its first reading
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)

    # Wi-Fi metadata may be unavailable even on a connected device.
    wifi_unknown: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class AuthLimit(Base):
    __tablename__ = "auth_limits"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    started: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    count: Mapped[int] = mapped_column(Integer)


class EmailChange(Base):
    __tablename__ = "email_changes"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    old_hash: Mapped[str] = mapped_column(String(64))
    new_hash: Mapped[str] = mapped_column(String(64))
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class Floor(Base):
    __tablename__ = "floors"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    hostel_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    block: Mapped[str] = mapped_column(String(20))
    level: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(default=True)
    revision: Mapped[int] = mapped_column(default=1)
    __table_args__ = (
        ForeignKeyConstraint(
            ["hostel_id", "block"], ["blocks.hostel_id", "blocks.code"], name="fk_floor_block"
        ),
        UniqueConstraint("hostel_id", "block", "level", name="uq_floor_level"),
        Index("uq_floor_name", hostel_id, block, func.lower(func.btrim(name)), unique=True),
        CheckConstraint("level BETWEEN -10 AND 200", name="ck_floor_level"),
        CheckConstraint("btrim(name) <> '' AND revision > 0", name="ck_floor_details"),
    )


class Room(Base):
    __tablename__ = "rooms"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    hostel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hostels.id"))
    block: Mapped[str] = mapped_column(String(20))
    floor: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(20))
    capacity: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        UniqueConstraint("hostel_id", "block", "number", name="uq_room_label"),
        ForeignKeyConstraint(
            ["hostel_id", "block", "floor"],
            ["floors.hostel_id", "floors.block", "floors.level"],
            name="fk_room_floor",
        ),
        ForeignKeyConstraint(
            ["hostel_id", "block"], ["blocks.hostel_id", "blocks.code"], name="fk_room_block"
        ),
        UniqueConstraint("id", "hostel_id", "capacity", name="uq_room_capacity"),
        CheckConstraint("capacity BETWEEN 0 AND 500", name="ck_room_capacity"),
        CheckConstraint("floor BETWEEN -10 AND 200", name="ck_room_floor"),
    )


class Allocation(Base):
    __tablename__ = "bed_allocations"
    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    hostel_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    capacity: Mapped[int] = mapped_column(Integer)
    bed: Mapped[int] = mapped_column(Integer)
    assignment_id: Mapped[uuid.UUID] = mapped_column(Uuid, default=new_id)
    __table_args__ = (
        UniqueConstraint("room_id", "bed", name="uq_room_bed"),
        ForeignKeyConstraint(
            ["student_id", "hostel_id"], ["students.user_id", "students.hostel_id"], name="fk_student_hostel"
        ),
        ForeignKeyConstraint(
            ["room_id", "hostel_id", "capacity"],
            ["rooms.id", "rooms.hostel_id", "rooms.capacity"],
            onupdate="CASCADE",
            name="fk_room_capacity",
        ),
        CheckConstraint("bed BETWEEN 1 AND capacity", name="ck_bed_range"),
    )


class LocationPolicy:
    """Append-only. Highest revision wins, including a suspension."""

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    polygon: Mapped[list] = mapped_column(JSONB)
    bssids: Mapped[list] = mapped_column(JSONB)
    max_accuracy_m: Mapped[int] = mapped_column(Integer)
    max_age_s: Mapped[int] = mapped_column(Integer)
    approved_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LocationRule(LocationPolicy, Base):
    __tablename__ = "location_rules"
    hostel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hostels.id"), primary_key=True)


class BlockLocationRule(LocationPolicy, Base):
    __tablename__ = "block_location_rules"
    block_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("blocks.id"), primary_key=True)


class LocationChallenge(Base):
    __tablename__ = "location_challenges"
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.user_id"), primary_key=True)
    nonce: Mapped[uuid.UUID] = mapped_column(Uuid)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"))
    hostel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hostels.id"))
    version: Mapped[int] = mapped_column(Integer)
    block_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("blocks.id", name="fk_challenge_block"))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Coverage(Base):
    __tablename__ = "warden_coverage"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    warden_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    regular_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    hostel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hostels.id"))
    block: Mapped[str | None] = mapped_column(String(20))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(String(240))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["hostel_id", "block"], ["blocks.hostel_id", "blocks.code"], name="fk_cover_block"
        ),
        CheckConstraint("ends_at > starts_at AND starts_at >= created_at", name="ck_cover_period"),
        CheckConstraint("regular_id IS NULL OR regular_id <> warden_id", name="ck_cover_regular"),
        CheckConstraint("btrim(reason) <> ''", name="ck_cover_reason"),
        Index("ix_cover_warden_end", "warden_id", "ends_at"),
        Index("ix_cover_hostel_end", "hostel_id", "ends_at"),
    )


class CoverageCancellation(Base):
    __tablename__ = "coverage_cancellations"
    coverage_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("warden_coverage.id"), primary_key=True)
    cancelled_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    cancelled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(String(240))
    __table_args__ = (CheckConstraint("btrim(reason) <> ''", name="ck_cover_cancel_reason"),)


class PlacementEvent(Base):
    """Point-in-time snapshots written only by the database trigger."""

    __tablename__ = "placement_events"
    __table_args__ = (Index("ix_placement_student", "student_id", "id"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    assignment_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(12))
    hostel_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    hostel: Mapped[str] = mapped_column(String(160))
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    block: Mapped[str] = mapped_column(String(20))
    floor: Mapped[int] = mapped_column(Integer)
    room: Mapped[str] = mapped_column(String(20))
    bed: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"))


class FaceConsent(Base):
    """Append-only record of student biometric consent and withdrawal decisions."""

    __tablename__ = "face_consents"
    __table_args__ = (
        CheckConstraint("decision IN ('granted','withdrawn')", name="ck_face_consent_decision"),
        CheckConstraint("channel IN ('mobile','admin_recorded')", name="ck_face_consent_channel"),
        CheckConstraint("btrim(consent_version) <> ''", name="ck_face_consent_version"),
        Index("ix_face_consent_student_id", "student_id", "id"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.user_id", ondelete="CASCADE"))
    decision: Mapped[str] = mapped_column(String(12))  # granted | withdrawn
    consent_version: Mapped[str] = mapped_column(String(20))
    channel: Mapped[str] = mapped_column(String(20))  # mobile | admin_recorded
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(String(240))
    ip: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class IdentityReview(Base):
    __tablename__ = "identity_reviews"
    __table_args__ = (
        CheckConstraint("kind IN ('manual','appeal','enrollment')", name="ck_review_kind"),
        CheckConstraint("status IN ('pending','confirmed','declined','cancelled')", name="ck_review_status"),
        Index("uq_review_pending", "student_id", unique=True, postgresql_where=text("status='pending'")),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.user_id"))
    kind: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12), default="pending")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    outcome: Mapped[str | None] = mapped_column(String(240))


class FaceTemplate(Base):
    __tablename__ = "face_templates"
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.user_id"), primary_key=True)
    consent_id: Mapped[int] = mapped_column(ForeignKey("face_consents.id"))
    review_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("identity_reviews.id"))
    ciphertext: Mapped[bytes]


class FaceChallenge(Base):
    __tablename__ = "face_challenges"
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.user_id"), primary_key=True)
    nonce: Mapped[uuid.UUID] = mapped_column(Uuid, default=new_id)
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    consent_id: Mapped[int] = mapped_column(ForeignKey("face_consents.id"))
    purpose: Mapped[str] = mapped_column(String(8))
    poses: Mapped[str] = mapped_column(String(40))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AbsencePolicy(Base):
    __tablename__ = "absence_policies"
    revision: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    recipients: Mapped[list] = mapped_column(JSONB)
    delay: Mapped[int]
    changed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Guardian(Base):
    __tablename__ = "absence_guardians"
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.user_id"), primary_key=True)
    email: Mapped[str | None] = mapped_column(String(254))
    revision: Mapped[int]


class AbsenceMail(Base):
    __tablename__ = "absence_mail"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roll_calls.id"))
    recipient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(16))
    fingerprint: Mapped[str] = mapped_column(String(64))
    policy: Mapped[int] = mapped_column(ForeignKey("absence_policies.revision"))
    due: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    state: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(default=0)
    __table_args__ = (
        UniqueConstraint("call_id","recipient_id","kind",name="uq_absence_recipient"),
        Index("ix_absence_due","state","due"),
    )


class Correction(Base):
    __tablename__ = "attendance_corrections"
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=new_id)
    call_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    student_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    revision: Mapped[int]
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(12),default="pending")
    submitted: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    reviewed: Mapped[datetime|None] = mapped_column(DateTime(timezone=True))
    reviewer: Mapped[uuid.UUID|None] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str|None] = mapped_column(String(240))
    __table_args__ = (
        ForeignKeyConstraint(["call_id","student_id"],["attendance_records.call_id","attendance_records.student_id"]),
        UniqueConstraint("call_id","student_id","revision",name="uq_correction_revision"),
        Index("ix_correction_review","status","submitted"),
    )


class PushTarget(Base):
    __tablename__ = "push_targets"
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("refresh_tokens.id",ondelete="CASCADE"),primary_key=True)
    digest: Mapped[str] = mapped_column(String(64),unique=True)
    ciphertext: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(2))
    reminders: Mapped[bool]
    results: Mapped[bool]


class PushJob(Base):
    __tablename__ = "push_jobs"
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("push_targets.session_id",ondelete="CASCADE"),primary_key=True)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roll_calls.id"),primary_key=True)
    event: Mapped[str] = mapped_column(String(32),primary_key=True)
    due: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int]
    __table_args__ = (Index("ix_push_due","due"),)


class OutingWindow(Base):
    """Scheduled Sunday/special outing release created by a Chief Warden or Warden."""

    __tablename__ = "outing_windows"
    __table_args__ = (
        ForeignKeyConstraint(["hostel_id","block"],["blocks.hostel_id","blocks.code"],name="fk_outing_block"),
        Index("ix_outing_windows_date_status","outing_date","status"),
        Index("uq_outing_window_category_date","category","outing_date",unique=True,
              postgresql_where=text("status = 'scheduled' AND category IS NOT NULL AND hostel_id IS NULL")),
        Index("uq_outing_window_hostel_block_date","hostel_id",text("COALESCE(block, '')"),"outing_date",unique=True,
              postgresql_where=text("status = 'scheduled' AND hostel_id IS NOT NULL")),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    category: Mapped[str | None] = mapped_column(String(5))
    hostel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hostels.id"))
    block: Mapped[str | None] = mapped_column(String(20))
    outing_date: Mapped[date] = mapped_column(Date)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    release_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    repeat_weekly: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(12), default="scheduled")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_by_role: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(240))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class OutingChangeRequest(Base):
    """Warden request asking a Chief Warden to edit or cancel a Chief-owned outing window."""

    __tablename__ = "outing_change_requests"
    __table_args__ = (Index("ix_outing_change_status","status","created_at"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    window_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("outing_windows.id"))
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    request_type: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(240))
    proposed_changes: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LeaveRequest(Base):
    """Digital Home Leave or Outing slip. Parent verification is mandatory for approval."""

    __tablename__ = "leave_requests"
    __table_args__ = (
        Index("ix_leave_hostel_status","hostel_id","status","departure_at"),
        Index("ix_leave_student","student_id",text("created_at DESC")),
        Index("ix_leave_member_id","hostel_member_id"),
        Index("ix_leave_outing_window","outing_window_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    pass_code: Mapped[str] = mapped_column(String(24), unique=True)
    pass_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.user_id"))
    hostel_member_id: Mapped[str | None] = mapped_column(String(30))
    roll_number: Mapped[str] = mapped_column(String(30))
    hostel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hostels.id"))
    block: Mapped[str | None] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(12))
    outing_window_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("outing_windows.id"))
    departure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expected_return_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    destination: Mapped[str] = mapped_column(String(160))
    reason: Mapped[str] = mapped_column(String(240))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    parent_verified: Mapped[bool | None] = mapped_column(Boolean)
    parent_verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    parent_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(240))
    checked_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_out_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_in_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    late_return: Mapped[bool] = mapped_column(Boolean, default=False)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LeaveEvent(Base):
    """Append-only digital register replacing paper hostel and gate registers."""

    __tablename__ = "leave_events"
    __table_args__ = (Index("ix_leave_events_request","request_id","id"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leave_requests.id"))
    event: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    actor_role: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(240))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
