import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictBool, field_validator, model_validator


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- auth -------------------------------------------------------------------
class OtpRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)  # roll number (student) or email (staff)
    password: str | None = Field(None, max_length=128)  # required for staff


class DeviceProof(BaseModel):
    device_uid: str = Field(min_length=4, max_length=100)
    platform: Literal["android", "ios"]
    model: str | None = Field(default=None, max_length=100)
    key_alg: Literal["ed25519", "p256"]
    public_key: str = Field(max_length=256)  # base64
    signature: str = Field(max_length=256)  # base64, over "<identifier>:<otp>"


class OtpVerify(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    otp: str = Field(pattern=r"^[0-9]{6}$")
    device: DeviceProof | None = None  # required for students


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str | None
    role: str
    user_id: uuid.UUID
    name: str


class RefreshIn(BaseModel):
    refresh_token: str | None = Field(None, max_length=128)


class ChangeEmail(BaseModel):
    email: EmailStr


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=10, max_length=128)


class ConfirmEmail(BaseModel):
    old_code: str = Field(pattern=r"^[0-9]{6}$")
    new_code: str = Field(pattern=r"^[0-9]{6}$")


# ---- hostels ----------------------------------------------------------------
class NamedBuilding(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("name", "code", check_fields=False, mode="before")
    @classmethod
    def clean_label(cls, value, info):
        if not isinstance(value, str) or not value.isprintable():
            raise ValueError("Use a printable label.")
        return value.strip().upper() if info.field_name == "code" else value.strip()


class BlockIn(NamedBuilding):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=120)


class HostelIn(BlockIn):
    category: Literal["boys", "girls"]


class BuildingPatch(NamedBuilding):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: StrictBool | None = None

    @model_validator(mode="after")
    def changes(self):
        changed = self.model_fields_set - {"revision"}
        if not changed or any(getattr(self, k) is None for k in changed):
            raise ValueError("Provide a non-empty change.")
        return self


class HostelPatch(BuildingPatch):
    category: Literal["boys", "girls"] | None = None


class BlockPatch(BuildingPatch):
    revision: int = Field(strict=True, ge=1)


class HostelOut(ORM):
    whole_hostel: bool = True
    category: Literal["boys", "girls"] | None
    id: uuid.UUID
    code: str
    name: str
    active: bool
    students: int = 0
    linked: int = 0


# ---- staff ------------------------------------------------------------------
class StaffIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    block_ids: list[uuid.UUID] = []
    categories: list[Literal["boys", "girls"]] = []
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    role: Literal["super_admin", "chief_warden", "warden", "gate_security"]
    password: str = Field(min_length=10, max_length=128)
    hostel_ids: list[uuid.UUID] = []


class StaffPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_revision: int | None = Field(None, ge=1, strict=True)
    block_ids: list[uuid.UUID] | None = None
    categories: list[Literal["boys", "girls"]] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    role: Literal["super_admin", "chief_warden", "warden", "gate_security"] | None = None
    status: Literal["active", "disabled"] | None = None
    password: str | None = Field(default=None, min_length=10, max_length=128)
    hostel_ids: list[uuid.UUID] | None = None


class StaffOut(BaseModel):
    access_revision: int
    block_ids: list[uuid.UUID]
    categories: list[str]
    block_names: list[str]
    id: uuid.UUID
    name: str
    email: str | None
    phone: str | None
    role: str
    status: str
    hostel_ids: list[uuid.UUID]
    created_at: datetime | None = None
    active_sessions: int = 0
    last_activity_at: datetime | None = None


class StaffActivityEntry(BaseModel):
    id: int
    action: str
    entity: str
    entity_id: str | None
    actor_name: str | None
    at: datetime


class StaffActivityOut(BaseModel):
    total: int
    items: list[StaffActivityEntry]


class PermissionRow(BaseModel):
    area: str
    super_admin: str
    chief_warden: str
    warden: str


# ---- students ---------------------------------------------------------------
class StudentIn(BaseModel):
    bed: int | None = Field(None, ge=1, le=500)
    name: str = Field(min_length=1, max_length=120)
    roll_number: str = Field(min_length=1, max_length=30)
    hostel_member_id: str | None = Field(default=None, max_length=30)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    hostel_id: uuid.UUID
    block: str | None = Field(default=None, max_length=20)
    room: str | None = Field(default=None, max_length=20)
    date_of_birth: date | None = None
    parent_name: str | None = Field(default=None, max_length=120)
    parent_phone: str | None = Field(default=None, max_length=20)


class StudentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    hostel_member_id: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=20)
    block: str | None = Field(default=None, max_length=20)
    room: str | None = Field(default=None, max_length=20)
    date_of_birth: date | None = None
    parent_name: str | None = Field(default=None, max_length=120)
    parent_phone: str | None = Field(default=None, max_length=20)


class ExitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_assignment: uuid.UUID | None = None


class TransferIn(ExitIn):
    bed: int | None = Field(None, ge=1, le=500)
    hostel_id: uuid.UUID
    block: str | None = Field(None, max_length=20)
    room: str | None = Field(None, max_length=20)


class StudentOut(BaseModel):
    floor: int | None = None
    bed: int | None = None
    assignment_id: uuid.UUID | None = None
    id: uuid.UUID
    name: str
    roll_number: str
    hostel_member_id: str | None = None
    email: str | None
    phone: str | None
    hostel_id: uuid.UUID
    block: str | None
    room: str | None
    date_of_birth: date | None
    parent_name: str | None
    parent_phone: str | None
    marking_mode: str
    joined_on: date
    left_on: date | None
    device_bound: bool


class StudentPage(BaseModel):
    total: int
    items: list[StudentOut]


class StudentDeviceHistory(BaseModel):
    id: uuid.UUID
    platform: str
    model: str | None
    status: str
    bound_at: datetime
    revoked_at: datetime | None


class StudentDeviceRequestHistory(BaseModel):
    id: uuid.UUID
    platform: str
    model: str | None
    status: str
    created_at: datetime
    decided_at: datetime | None
    decided_by_name: str | None
    decision_note: str | None


class StudentEventHistory(BaseModel):
    id: int
    action: str
    actor_name: str | None
    actor_role: str | None
    before: dict | None
    after: dict | None
    at: datetime


class StudentHistoryOut(BaseModel):
    student_id: uuid.UUID
    account_status: str
    registered_at: datetime
    active_sessions: int
    devices: list[StudentDeviceHistory]
    device_requests: list[StudentDeviceRequestHistory]
    total_events: int
    events: list[StudentEventHistory]


class ImportResult(BaseModel):
    created: int
    errors: list[dict]


# ---- devices ----------------------------------------------------------------
class DeviceChangeOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    roll_number: str
    platform: str
    model: str | None
    status: str
    created_at: datetime
    decision_note: str | None


class DecisionIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)


# ---- audit ------------------------------------------------------------------
class AuditOut(ORM):
    id: int
    actor_id: uuid.UUID | None
    action: str
    entity: str
    entity_id: str | None
    before: dict | None
    after: dict | None
    ip: str | None
    at: datetime


# ---- pilot survey -----------------------------------------------------------
class SurveyReading(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0, le=10000)
    is_mock: bool = False
    taken_at: datetime | None = None


class SurveySampleIn(BaseModel):
    hostel_id: uuid.UUID
    place_type: Literal[
        "room",
        "corridor",
        "courtyard",
        "terrace",
        "common_area",
        "outside_5m",
        "outside_10m",
        "outside_20m",
        "corner",
    ]
    corner_no: int | None = Field(default=None, ge=1, le=60)
    floor: int | None = Field(default=None, ge=-2, le=30)
    note: str | None = Field(default=None, max_length=200)
    platform: Literal["android", "ios"] | None = None
    model: str | None = Field(default=None, max_length=100)
    wifi_unknown: bool = False
    wifi_connected: bool = False
    wifi_ssid: str | None = Field(default=None, max_length=64)
    wifi_bssid: str | None = Field(default=None, max_length=17)
    readings: list[SurveyReading] = Field(default=[], max_length=20)  # empty = no GPS fix at this spot
    first_fix_ms: int | None = Field(default=None, ge=0)


class SurveySampleOut(ORM):
    id: uuid.UUID
    hostel_id: uuid.UUID
    place_type: str
    corner_no: int | None
    floor: int | None
    note: str | None
    platform: str | None
    model: str | None
    wifi_unknown: bool
    wifi_connected: bool
    wifi_ssid: str | None
    wifi_bssid: str | None
    readings: list[dict]
    lat: float | None
    lng: float | None
    median_accuracy_m: float | None
    worst_accuracy_m: float | None
    first_fix_ms: int | None
    created_at: datetime
