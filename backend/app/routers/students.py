"""Student records. Wardens work only inside their own hostels; students have no access here."""

import hmac
import io
import uuid
from datetime import date, datetime, timedelta
from zipfile import ZipFile

from defusedxml.ElementTree import iterparse
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .. import housing
from ..config import settings
from ..db import get_db
from ..deps import allowed_hostel_ids, audit, err, lock_session, require_roles, scope
from ..identity import clear_identity
from ..lifecycle import invalidate, invalidate_location, lock_user, throttle
from ..models import (
    STAFF_ROLES,
    Allocation,
    AuditLog,
    Device,
    DeviceChangeRequest,
    EmailChange,
    Guardian,
    Hostel,
    LeaveEvent,
    LeaveRequest,
    PlacementEvent,
    RefreshToken,
    Room,
    Student,
    User,
    now,
)
from ..notify import send_code
from ..schemas import (
    ChangeEmail,
    ConfirmEmail,
    ExitIn,
    ImportResult,
    StudentDeviceHistory,
    StudentDeviceRequestHistory,
    StudentEventHistory,
    StudentHistoryOut,
    StudentIn,
    StudentOut,
    StudentPage,
    StudentPatch,
    TransferIn,
)
from ..security import hash_otp, new_otp

router = APIRouter(prefix="/students", tags=["students"])

WRITE_ROLES = ("super_admin", "warden")
IMPORT_COLUMNS = [
    "roll_number",
    "name",
    "email",
    "phone",
    "date_of_birth",
    "hostel_code",
    "block",
    "room",
    "parent_name",
    "parent_phone",
]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _out(db: Session, s: Student) -> StudentOut:
    bound = (
        db.scalar(
            select(func.count())
            .select_from(Device)
            .where(Device.student_id == s.user_id, Device.status == "active")
        )
        > 0
    )
    a = db.get(Allocation, s.user_id) if housing.installed(db) else None
    return _student_out(s, bound, a, db.get(Room, a.room_id).floor if a else None)


def _student_out(s: Student, bound: bool, a: Allocation | None, floor: int | None) -> StudentOut:
    u = s.user
    return StudentOut(
        id=s.user_id,
        name=u.name,
        roll_number=s.roll_number,
        hostel_member_id=s.hostel_member_id,
        email=u.email,
        phone=u.phone,
        hostel_id=s.hostel_id,
        floor=floor,
        bed=a.bed if a else None,
        assignment_id=a.assignment_id if a else None,
        block=s.block,
        room=s.room,
        date_of_birth=s.date_of_birth,
        parent_name=s.parent_name,
        parent_phone=s.parent_phone,
        marking_mode=s.marking_mode,
        joined_on=s.joined_on,
        left_on=s.left_on,
        device_bound=bound,
    )


def _get_scoped(db: Session, user: User, student_id: uuid.UUID) -> Student:
    lock_user(db, student_id)
    s = db.get(Student, student_id)
    if s is None:
        raise err(404, "NOT_FOUND", "Student not found.")
    scope(user, db).check(s.hostel_id, s.block)
    return s


def member_id(value):
    if not value:
        return None
    value = value.strip()
    if not value or not value.isprintable() or not value.isascii():
        raise err(422, "INVALID_ID", "Use a printable Hostel ID.")
    return value.upper()


def _create(db: Session, data: StudentIn) -> Student:
    roll = data.roll_number.strip().upper()
    email = data.email.lower()
    if not roll or "@" in roll or len(roll) > 30 or not data.name.strip():
        raise err(400, "BAD_STUDENT", "Invalid roll number or name.")
    if db.scalar(select(Student).where(func.upper(Student.roll_number) == roll)):
        raise err(409, "ROLL_EXISTS", f"Roll number {roll} already exists.")
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise err(409, "EMAIL_EXISTS", f"Email {email} is already in use.")
    housing.active(db, data.hostel_id)
    user = User(role="student", name=data.name.strip(), email=email, phone=data.phone)
    db.add(user)
    db.flush()
    student = Student(
        user_id=user.id,
        roll_number=roll,
        hostel_member_id=member_id(data.hostel_member_id),
        hostel_id=data.hostel_id,
        block=data.block,
        room=data.room,
        date_of_birth=data.date_of_birth,
        parent_name=data.parent_name,
        parent_phone=data.parent_phone,
    )
    db.add(student)
    db.flush()
    housing.place(db, student, data.bed)
    return student


@router.get("", response_model=StudentPage)
def list_students(
    hostel_id: uuid.UUID | None = None,
    block: str | None = None,
    q: str | None = Query(default=None, description="Search name, roll number or room"),
    include_left: bool = False,
    linked: bool | None = None,
    unassigned: bool = False,
    room_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    query = select(Student).join(User, User.id == Student.user_id)
    query = query.where(scope(user, db).predicate(Student))
    if hostel_id:
        query = query.where(Student.hostel_id == hostel_id)
    if block:
        query = query.where(Student.block == block)
    if room_id and not housing.installed(db):
        raise err(503, "MIGRATION_PENDING", "Apply database migration 0004.")
    if room_id:
        query = query.where(
            select(Allocation.student_id)
            .correlate(Student)
            .where(Allocation.student_id == Student.user_id, Allocation.room_id == room_id)
            .exists()
        )
    if unassigned and housing.installed(db):
        query = query.where(
            ~select(Allocation.student_id)
            .correlate(Student)
            .where(Allocation.student_id == Student.user_id)
            .exists()
        )
    if linked is not None:
        has_phone = (
            select(Device.id).where(Device.student_id == Student.user_id, Device.status == "active").exists()
        )
        query = query.where(has_phone if linked else ~has_phone)
    if not include_left:
        query = query.where(Student.left_on.is_(None))
    if q:
        term = q.strip()
        query = query.where(
            or_(
                Student.hostel_member_id.icontains(term, autoescape=True),
                User.name.icontains(term, autoescape=True),
                Student.roll_number.icontains(term, autoescape=True),
                Student.room.icontains(term, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    page = query.options(joinedload(Student.user)).order_by(Student.roll_number).limit(limit).offset(offset)
    # Read scope, student labels and the verified bed in one statement.
    if housing.installed(db):
        rows = db.execute(
            page.add_columns(Allocation, Room.floor)
            .outerjoin(Allocation, Allocation.student_id == Student.user_id)
            .outerjoin(Room, Room.id == Allocation.room_id)
        ).all()
    else:
        rows = [(s, None, None) for s in db.scalars(page)]
    ids = [s.user_id for s, _, _ in rows]
    linked_ids = set(
        db.scalars(select(Device.student_id).where(Device.student_id.in_(ids), Device.status == "active"))
    )
    items = [_student_out(s, s.user_id in linked_ids, a, floor) for s, a, floor in rows]
    for item in items:
        item.date_of_birth = item.parent_name = item.parent_phone = None
    return StudentPage(total=total, items=items)


@router.post("", response_model=StudentOut, status_code=201)
def create_student(
    body: StudentIn,
    request: Request,
    user: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    if db.get(Hostel, body.hostel_id) is None:
        raise err(400, "HOSTEL_UNKNOWN", "Hostel not found.")
    scope(user, db).check(body.hostel_id, housing.label(body.block))
    student = _create(db, body)
    audit(
        db,
        request,
        user,
        "student.created",
        "student",
        student.user_id,
        after={"roll_number": student.roll_number, **housing.position(db, student)},
    )
    db.commit()
    return _out(db, student)


@router.get("/import/template")
def import_template(_: User = Depends(require_roles(*WRITE_ROLES))):
    wb = Workbook()
    ws = wb.active
    ws.title = "students"
    ws.append([*IMPORT_COLUMNS, "bed", "hostel_member_id"])
    ws.append(
        [
            "21CS001",
            "Sample Student",
            "21cs001@university.edu",
            "9000000000",
            "2004-06-15",
            "BH1",
            "A",
            "101",
            "Parent Name",
            "9000000001",
            None,
        ]
    )
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf, media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="students_template.xlsx"'}
    )


def _cell(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Excel stores phone and room numbers as floats
    text = str(value).strip()
    return text or None


def _to_date(value) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


@router.post("/import", response_model=ImportResult)
def import_students(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    """Each valid row is created; each bad row is reported with its Excel row number."""
    raw = file.file.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024:
        raise err(413, "FILE_LIMIT", "Maximum size is 10 MiB.")
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if (
                len(entries) > 100
                or sum(e.file_size for e in entries) > 25 * 1024 * 1024
                or any(e.filename.endswith(".bin") for e in entries)
            ):
                raise ValueError
            # Bound dimensions before openpyxl expands sparse rows, reject all formulas.
            for entry in entries:
                if entry.filename.startswith("xl/worksheets/") and entry.filename.endswith(".xml"):
                    with archive.open(entry) as stream:
                        cells = 0
                        for _, element in iterparse(stream, events=("end",), forbid_dtd=True):
                            tag = element.tag.rsplit("}", 1)[-1]
                            if tag == "c":
                                cells += 1
                            if (
                                tag == "f"
                                or cells > 64032
                                or (tag == "row" and int(element.get("r", "0")) > 2001)
                            ):
                                raise ValueError
                            element.clear()
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
        try:
            if len(wb.worksheets) != 1 or wb.active != wb.worksheets[0]:
                raise ValueError
            sheet = wb.worksheets[0]
            sheet.reset_dimensions()
            data = []
            for row in sheet.iter_rows(max_col=32):
                if len(data) >= 2001 or any(cell.data_type == "f" for cell in row):
                    raise ValueError
                data.append([cell.value for cell in row])
        finally:
            wb.close()
    except Exception:  # noqa: BLE001 - normalize third-party parser errors at the file boundary
        raise err(
            400, "BAD_FILE", "Use one .xlsx template sheet with up to 2000 students and no formulas."
        ) from None
    rows = iter(data)
    header = [(_cell(c) or "").lower() for c in next(rows, [])]
    missing = [c for c in IMPORT_COLUMNS if c not in header]
    if any(header.count(c) > 1 for c in [*IMPORT_COLUMNS, "bed", "hostel_member_id"]):
        raise err(400, "BAD_HEADER", "Duplicate columns.")
    if missing:
        raise err(400, "BAD_HEADER", "Missing columns: " + ", ".join(missing))
    col = {name: header.index(name) for name in IMPORT_COLUMNS}
    if "hostel_member_id" in header:
        col["hostel_member_id"] = header.index("hostel_member_id")
    if "bed" in header:
        col["bed"] = header.index("bed")
    allowed = allowed_hostel_ids(user, db)
    lookup = select(Hostel)
    if allowed is not None:
        lookup = lookup.where(Hostel.id.in_(allowed))
    hostels = {h.code.upper(): h for h in db.scalars(lookup)}
    targets = {
        hostels[code].id
        for r in data[1:]
        if len(r) > col["hostel_code"]
        if (code := str(r[col["hostel_code"]] or "").strip().upper()) in hostels
    }
    if targets:
        housing.lock_hostels(db, *targets)
    created, errors = 0, []
    for row_no, row in enumerate(rows, start=2):
        if row is None or all(c in (None, "") for c in row):
            continue

        def get(name, current=row):
            return current[col[name]] if col[name] < len(current) else None

        try:
            hostel = hostels.get((_cell(get("hostel_code")) or "").upper())
            if hostel is None:
                raise ValueError("unknown hostel_code")
            scope(user, db).check(hostel.id, housing.label(_cell(get("block"))))
            bed = _cell(get("bed")) if "bed" in col else None
            if bed and (not bed.isascii() or not bed.isdecimal() or len(bed) > 3):
                raise ValueError("Bed must be a whole number from 1 to 500.")
            data = StudentIn(
                bed=int(bed) if bed else None,
                hostel_member_id=_cell(get("hostel_member_id")) if "hostel_member_id" in col else None,
                name=_cell(get("name")) or "",
                roll_number=_cell(get("roll_number")) or "",
                email=_cell(get("email")) or "",
                phone=_cell(get("phone")),
                hostel_id=hostel.id,
                block=_cell(get("block")),
                room=_cell(get("room")),
                date_of_birth=_to_date(get("date_of_birth")),
                parent_name=_cell(get("parent_name")),
                parent_phone=_cell(get("parent_phone")),
            )
            with db.begin_nested():  # a failed row does not undo the rows before it
                added = _create(db, data)
                audit(
                    db,
                    request,
                    user,
                    "student.created",
                    "student",
                    added.user_id,
                    after={
                        "roll_number": added.roll_number,
                        "source": "excel",
                        **housing.position(db, added),
                    },
                )
                if housing.managed(db, hostel.id):
                    audit(
                        db,
                        request,
                        user,
                        "bed.assigned",
                        "student",
                        added.user_id,
                        after=housing.position(db, added),
                    )
            created += 1
        except ValidationError as exc:
            first = exc.errors()[0]
            errors.append({"row": row_no, "error": f"{first['loc'][0]}: {first['msg']}"})
        except ValueError as exc:
            errors.append({"row": row_no, "error": str(exc)})
        except (HTTPException, IntegrityError) as exc:
            detail = getattr(exc, "detail", None)
            errors.append(
                {
                    "row": row_no,
                    "error": detail["message"] if isinstance(detail, dict) else "could not create",
                }
            )
    audit(
        db,
        request,
        user,
        "student.imported",
        "student",
        None,
        after={"created": created, "errors": len(errors), "file": file.filename},
    )
    db.commit()
    return ImportResult(created=created, errors=errors)


@router.get("/me/profile")
def get_own_profile(
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    s = db.get(Student, user.id)
    if s is None or s.left_on is not None:
        raise err(403, "INACTIVE_STUDENT", "Active student record required.")
    return {
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "roll_number": s.roll_number,
        "hostel_member_id": s.hostel_member_id,
        "personal_email": s.personal_email,
        "date_of_birth": str(s.date_of_birth) if s.date_of_birth else None,
        "academic_year": s.academic_year,
        "department": s.department,
        "branch": s.branch,
        "section": s.section,
        "parent_name": s.parent_name,
        "parent_phone": s.parent_phone,
    }


@router.patch("/me/profile")
def update_own_profile(
    body: dict,
    request: Request,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    allowed_fields = {
        "phone",
        "personal_email",
        "date_of_birth",
        "academic_year",
        "department",
        "branch",
        "section",
    }
    extra = set(body.keys()) - allowed_fields
    if extra:
        raise err(422, "FORBIDDEN_FIELDS", "Cannot update restricted fields.")
    locked = lock_user(db, user.id)
    if locked is None or locked.status != "active":
        raise err(401, "USER_DISABLED", "Account is not active.")
    s = db.get(Student, user.id)
    if s is None or s.left_on is not None:
        raise err(403, "INACTIVE_STUDENT", "Active student record required.")

    def _clean(val, limit):
        if val is None:
            return None
        if not isinstance(val, str):
            raise err(422, "INVALID_FIELD", "Use a text value.")
        text_val = val.strip()
        if not text_val:
            return None
        if len(text_val) > limit or not text_val.isprintable():
            raise err(400, "INVALID_FIELD", "Invalid profile value.")
        return text_val

    if "phone" in body:
        user.phone = _clean(body["phone"], 20)
    if "personal_email" in body:
        pe = _clean(body["personal_email"], 254)
        if pe and ("@" not in pe or "." not in pe.split("@")[-1]):
            raise err(400, "INVALID_EMAIL", "Enter a valid personal email address.")
        s.personal_email = pe.lower() if pe else None
    if "date_of_birth" in body:
        raw_dob = _clean(body["date_of_birth"], 10)
        try:
            s.date_of_birth = date.fromisoformat(raw_dob) if raw_dob else None
            if s.date_of_birth and s.date_of_birth >= date.today():
                raise ValueError
        except ValueError:
            raise err(400, "INVALID_DOB", "Use YYYY-MM-DD for date of birth.") from None
    if "academic_year" in body:
        s.academic_year = _clean(body["academic_year"], 20)
    if "department" in body:
        s.department = _clean(body["department"], 80)
    if "branch" in body:
        s.branch = _clean(body["branch"], 80)
    if "section" in body:
        s.section = _clean(body["section"], 20)
    audit(
        db,
        request,
        user,
        "student.profile_completed",
        "student",
        user.id,
        after={"fields": sorted(body.keys()), "hostel_member_id": s.hostel_member_id},
    )
    db.commit()
    return {
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "roll_number": s.roll_number,
        "hostel_member_id": s.hostel_member_id,
        "personal_email": s.personal_email,
        "date_of_birth": str(s.date_of_birth) if s.date_of_birth else None,
        "academic_year": s.academic_year,
        "department": s.department,
        "branch": s.branch,
        "section": s.section,
        "parent_name": s.parent_name,
        "parent_phone": s.parent_phone,
    }


@router.get("/{student_id}", response_model=StudentOut)
def get_student(
    student_id: uuid.UUID, user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)
):
    return _out(db, _get_scoped(db, user, student_id))


@router.get("/{student_id}/placements")
def placements(
    student_id: uuid.UUID,
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    # Former buildings can be outside even a current Warden's authorized area.
    _get_scoped(db, user, student_id)
    query = select(PlacementEvent).where(PlacementEvent.student_id == student_id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    events = db.scalars(query.order_by(PlacementEvent.id.desc()).limit(limit).offset(offset))
    return {
        "total": total,
        "items": [
            {
                "id": e.id,
                "kind": e.kind,
                "at": e.at,
                "hostel": e.hostel,
                "block": e.block,
                "floor": e.floor,
                "room": e.room,
                "bed": e.bed,
            }
            for e in events
        ],
    }


@router.get("/{student_id}/history", response_model=StudentHistoryOut)
def get_student_history(
    student_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    """Detailed account status, device history, phone requests and registration timeline."""
    s = _get_scoped(db, user, student_id)
    stamp = now()
    active_sessions = (
        db.scalar(
            select(func.count(RefreshToken.id)).where(
                RefreshToken.user_id == s.user_id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > stamp,
            )
        )
        or 0
    )
    devices = [
        StudentDeviceHistory(
            id=d.id,
            platform=d.platform,
            model=d.model,
            status=d.status,
            bound_at=d.bound_at,
            revoked_at=d.revoked_at,
        )
        for d in db.scalars(
            select(Device).where(Device.student_id == s.user_id).order_by(Device.bound_at.desc(), Device.id)
        )
    ]
    req_rows = db.execute(
        select(
            DeviceChangeRequest.id,
            DeviceChangeRequest.platform,
            DeviceChangeRequest.model,
            DeviceChangeRequest.status,
            DeviceChangeRequest.created_at,
            DeviceChangeRequest.decided_at,
            User.name.label("decided_by_name"),
            DeviceChangeRequest.decision_note,
        )
        .outerjoin(User, User.id == DeviceChangeRequest.decided_by)
        .where(DeviceChangeRequest.student_id == s.user_id)
        .order_by(DeviceChangeRequest.created_at.desc(), DeviceChangeRequest.id)
    ).mappings()
    device_requests = [StudentDeviceRequestHistory(**dict(row)) for row in req_rows]
    cutoff = now() - timedelta(hours=24)
    for item in device_requests:
        if item.status == "pending" and item.created_at <= cutoff:
            item.status = "expired"
        if user.role != "super_admin":
            item.decision_note = None

    event_query = (
        select(
            AuditLog.id,
            AuditLog.action,
            User.name.label("actor_name"),
            User.role.label("actor_role"),
            AuditLog.before,
            AuditLog.after,
            AuditLog.at,
        )
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.entity == "student", AuditLog.entity_id == str(s.user_id))
    )
    total_events = db.scalar(select(func.count()).select_from(event_query.subquery())) or 0
    event_rows = db.execute(event_query.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).mappings()
    events = [StudentEventHistory(**dict(row)) for row in event_rows]
    if user.role != "super_admin":
        # A resident may have moved from another category or block.
        for event in events:
            event.before = event.after = None

    return StudentHistoryOut(
        student_id=s.user_id,
        account_status=s.user.status,
        registered_at=s.user.created_at,
        active_sessions=active_sessions,
        devices=devices,
        device_requests=device_requests,
        total_events=total_events,
        events=events,
    )


@router.patch("/{student_id}", response_model=StudentOut)
def update_student(
    student_id: uuid.UUID,
    body: StudentPatch,
    request: Request,
    user: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    s = _get_scoped(db, user, student_id)
    changes = body.model_dump(exclude_unset=True)
    if "hostel_member_id" in changes:
        changes["hostel_member_id"] = member_id(changes["hostel_member_id"])
    if {"block", "room"} & changes.keys():
        housing.active(db, s.hostel_id)
        if housing.managed(db, s.hostel_id) or s.left_on:
            raise err(409, "USE_ALLOCATION", "Use Rooms to change a bed assignment.")
        if "block" in changes:
            invalidate_location(db, student_id)
            scope(user, db).check(s.hostel_id, housing.label(changes["block"]))
            changes["block"] = housing.provisional_block(db, s.hostel_id, changes["block"])
    if "email" in changes:
        raise err(403, "EMAIL_VERIFICATION", "Use verified email change.")
    if "name" in changes and not (changes["name"] or "").strip():
        raise err(400, "INVALID_NAME", "Name required.")
    if any(
        k in changes and changes[k] != getattr(s, k)
        for k in ("parent_name", "parent_phone", "hostel_member_id", "block")
    ):
        cancel_unused_passes(db, s.user_id, user)
    if any(k in changes and changes[k] != getattr(s, k) for k in ("parent_name", "parent_phone")):
        clear_guardian(db, s.user_id, request, user)
    before = {}
    for key, value in changes.items():
        target = s.user if key in ("name", "phone") else s
        before[key] = str(getattr(target, key)) if getattr(target, key) is not None else None
        setattr(target, key, value)
    audit(
        db,
        request,
        user,
        "student.updated",
        "student",
        s.user_id,
        before=before,
        after={k: (str(v) if v is not None else None) for k, v in changes.items()},
    )
    db.commit()
    return _out(db, s)


def cancel_unused_passes(db, sid, actor):
    for leave in db.scalars(
        select(LeaveRequest)
        .where(LeaveRequest.student_id == sid, LeaveRequest.status.in_(("approved", "pending")))
        .order_by(LeaveRequest.id)
        .with_for_update()
    ):
        leave.status = "cancelled"
        leave.pass_hash = None
        leave.revision += 1
        db.add(
            LeaveEvent(
                request_id=leave.id,
                event="cancelled",
                actor_id=actor.id,
                actor_role=actor.role,
                note="Resident details changed. Reapply with current information.",
            )
        )


def clear_guardian(db, student_id, request, actor):
    contact = db.get(Guardian, student_id, with_for_update=True)
    if contact and contact.email:
        contact.email = None
        contact.revision += 1
        audit(
            db,
            request,
            actor,
            "absence.guardian",
            "student",
            student_id,
            after={"authorized": False, "revision": contact.revision},
        )


def _revoke_device_and_sessions(db: Session, student_id: uuid.UUID) -> None:
    for d in db.scalars(select(Device).where(Device.student_id == student_id, Device.status == "active")):
        d.status, d.revoked_at = "revoked", now()
    invalidate(db, student_id)


@router.post("/{student_id}/transfer", response_model=StudentOut)
def transfer_student(
    student_id: uuid.UUID,
    body: TransferIn,
    request: Request,
    user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    s = _get_scoped(db, user, student_id)
    destination = housing.lock_hostels(db, s.hostel_id, body.hostel_id).get(body.hostel_id)
    if s.left_on or not destination or not destination.active or s.hostel_id == destination.id:
        raise err(400, "INVALID_TRANSFER", "Choose another active hostel for a current student.")
    housing.verify_assignment(db, s, body.expected_assignment)
    before = housing.position(db, s)
    housing.release(db, s)
    clear_identity(db, s, leaving=True)
    cancel_unused_passes(db, s.user_id, user)
    invalidate(db, s.user_id)
    s.hostel_id, s.block, s.room = body.hostel_id, body.block, body.room
    db.flush()
    housing.place(db, s, body.bed)
    audit(
        db,
        request,
        user,
        "student.transferred",
        "student",
        s.user_id,
        before=before,
        after=housing.position(db, s),
    )
    db.commit()
    return _out(db, s)


@router.post("/{student_id}/exit", response_model=StudentOut)
def exit_student(
    student_id: uuid.UUID,
    request: Request,
    body: ExitIn | None = None,
    user: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    """Student leaves the hostel: login stops at once. Delete the face template and close outstanding requests."""
    s = _get_scoped(db, user, student_id)
    if s.left_on is None:
        housing.lock_hostels(db, s.hostel_id)
        housing.verify_assignment(db, s, body.expected_assignment if body else None)
        before = housing.position(db, s)
        housing.release(db, s)
        clear_identity(db, s, leaving=True)
        clear_guardian(db, s.user_id, request, user)
        cancel_unused_passes(db, s.user_id, user)
        s.left_on = date.today()
        _revoke_device_and_sessions(db, s.user_id)
        audit(
            db,
            request,
            user,
            "student.exited",
            "student",
            s.user_id,
            before=before,
            after={"left_on": str(s.left_on)},
        )
        db.commit()
    return _out(db, s)


@router.post("/{student_id}/device/revoke", response_model=StudentOut)
def revoke_device(
    student_id: uuid.UUID,
    request: Request,
    expected_device_id: uuid.UUID | None = None,
    user: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    """Lost or stolen phone: a replacement still requires approval."""
    s = _get_scoped(db, user, student_id)
    if expected_device_id and not db.scalar(
        select(Device.id).where(
            Device.student_id == student_id, Device.status == "active", Device.id == expected_device_id
        )
    ):
        raise err(409, "DEVICE_CHANGED", "This phone is no longer linked. Refresh the directory.")
    _revoke_device_and_sessions(db, s.user_id)
    audit(db, request, user, "device.revoked", "student", s.user_id)
    db.commit()
    return _out(db, s)


@router.post("/{student_id}/email-change")
def request_email_change(
    student_id: uuid.UUID,
    body: ChangeEmail,
    request: Request,
    user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    throttle(db, request, "email-change", str(student_id), 3)
    student = _get_scoped(db, user, student_id)
    new = body.email.lower()
    if (
        student.left_on
        or not student.user.email
        or student.user.status != "active"
        or db.scalar(select(User.id).where(func.lower(User.email) == new))
    ):
        raise err(409, "INELIGIBLE", "Check account and target address.")
    old_code, new_code = new_otp(), new_otp()
    while old_code == new_code:
        new_code = new_otp()
    db.merge(
        EmailChange(
            user_id=student_id,
            email=new,
            old_hash=hash_otp(student_id, "old:" + old_code),
            new_hash=hash_otp(student_id, "new:" + new_code),
            attempts=0,
            expires=now() + timedelta(seconds=settings.otp_ttl_seconds),
        )
    )
    if settings.dev_mode:
        raise err(503, "SMTP_REQUIRED", "Email recovery requires real email delivery with DEV_MODE disabled.")
    lock_session(db)
    send_code(
        student.user.email,
        old_code,
        f"An administrator requested changing your sign-in address to {new}. Approve only in your account.",
    )
    send_code(new, new_code, "Verify your new sign-in address.")
    audit(db, request, user, "email.requested", "student", student_id)
    db.commit()
    return {"sent": True}


@router.post("/{student_id}/email-change/confirm")
def confirm_email_change(
    student_id: uuid.UUID,
    body: ConfirmEmail,
    request: Request,
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    if user.id != student_id:
        raise err(403, "FORBIDDEN", "Own account only.")
    lock_user(db, student_id)
    change = db.get(EmailChange, student_id)
    if not change or change.expires <= now() or change.attempts >= settings.otp_max_attempts:
        raise err(400, "EXPIRED", "Request a new change.")
    valid = hmac.compare_digest(change.old_hash, hash_otp(student_id, "old:" + body.old_code))
    valid &= hmac.compare_digest(change.new_hash, hash_otp(student_id, "new:" + body.new_code))
    if not valid:
        change.attempts += 1
        db.commit()
        raise err(400, "INVALID", "Invalid codes.")
    user.email = change.email
    invalidate(db, student_id)
    audit(db, request, user, "email.changed", "student", student_id)
    db.commit()
    return {"changed": True}
