"""Staff attendance summaries from frozen roll-call membership."""

from datetime import date, datetime, time, timedelta
from io import BytesIO
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import String, and_, cast, func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, err, require_roles, scope
from ..models import (
    STAFF_ROLES,
    AttendanceRecord,
    AuditLog,
    Block,
    Correction,
    Hostel,
    RollCall,
    RollMember,
    User,
    now,
)
from .roll_calls import IST

router = APIRouter(prefix="/reports", tags=["reports"])
COUNTS = ("present", "late", "absent", "leave", "pending")


def summarize(counts):
    attended = counts["present"] + counts["late"]
    denominator = attended + counts["absent"]
    return {
        **counts,
        "entries": sum(counts.values()),
        "rate": round(100 * attended / denominator, 1) if denominator else None,
    }


@router.get("/attendance")
def attendance_report(
    start: date,
    end: date,
    response: Response,
    hostel_id: UUID | None = None,
    block_id: UUID | None = None,
    final_only: bool = True,
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    if not 0 <= (end - start).days < 93 or end == date.max or start.year < 2000:
        raise err(422, "DATE_RANGE", "Choose 1 to 93 consecutive days from 2000 onwards.")
    response.headers["Cache-Control"] = "private, no-store"
    final = (
        select(AuditLog.id)
        .where(
            AuditLog.action == "attendance.finalized",
            AuditLog.entity == "roll_call",
            AuditLog.entity_id == cast(RollCall.id, String),
        )
        .exists()
    )
    query = (
        select(
            RollCall.id,
            RollCall.starts_at,
            Hostel.name.label("hostel"),
            Hostel.id.label("hostel_id"),
            Block.id.label("block_id"),
            Block.name.label("block"),
            final.label("finalized"),
            *(func.count().filter(AttendanceRecord.status == status).label(status) for status in COUNTS[:-1]),
            func.count().filter(AttendanceRecord.status.is_(None)).label("pending"),
        )
        .select_from(RollCall)
        .join(Block)
        .join(Hostel)
        .join(RollMember, RollMember.call_id == RollCall.id)
        .outerjoin(
            AttendanceRecord,
            and_(
                AttendanceRecord.call_id == RollMember.call_id,
                AttendanceRecord.student_id == RollMember.student_id,
            ),
        )
        .where(
            scope(user, db).predicate(Block),
            RollCall.opened_at.is_not(None),
            RollCall.starts_at >= datetime.combine(start, time.min, IST),
            RollCall.starts_at < datetime.combine(end + timedelta(days=1), time.min, IST),
        )
        .group_by(RollCall.id, Block.id, Hostel.id)
        .order_by(RollCall.starts_at.desc(), Hostel.name, Block.name, RollCall.id)
    )
    if hostel_id:
        query = query.where(Hostel.id == hostel_id)
    if block_id:
        query = query.where(Block.id == block_id)
    if final_only:
        query = query.where(final)
    calls = []
    totals = dict.fromkeys(COUNTS, 0)
    for row in db.execute(query.limit(5001)).mappings():
        if len(calls) == 5000:
            raise err(422, "TOO_MANY", "Narrow the dates or select a hostel or block.")
        counts = {key: row[key] for key in COUNTS}
        for key in COUNTS:
            totals[key] += row[key]
        calls.append({**row, **summarize(counts), "starts_at": row.starts_at.astimezone(IST).isoformat()})
    return dict(
        start=start, end=end, final_only=final_only, generated=now(), totals=summarize(totals), calls=calls
    )


@router.get("/overview")
def overview(
    response: Response,
    days: int = 1,
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    if days not in (1, 7, 30):
        raise err(422, "RANGE", "Choose today, 7 days or 30 days.")
    end = now().astimezone(IST).date()
    start = end - timedelta(days=days - 1)
    report = attendance_report(start, end, response, final_only=False, user=user, db=db)
    blocks = {}
    totals = dict.fromkeys(COUNTS, 0)
    unfinished = pending = 0
    for call in report["calls"]:
        row = blocks.setdefault(
            call["block_id"],
            {
                **{key: call[key] for key in ("hostel", "hostel_id", "block", "block_id")},
                "counts": dict.fromkeys(COUNTS, 0),
                "unfinished": 0,
                "pending_beds": 0,
                "finalized": 0,
            },
        )
        if not call["finalized"]:
            unfinished += 1
            pending += call["pending"]
            row["pending_beds"] += call["pending"]
            row["unfinished"] += 1
            continue
        row["finalized"] += 1
        for key in COUNTS:
            row["counts"][key] += call[key]
            totals[key] += call[key]
    rows = []
    for row in blocks.values():
        row.update(summarize(row.pop("counts")))
        rows.append(row)
    rows.sort(key=lambda r: (-r["pending_beds"], -r["unfinished"], -r["absent"], r["hostel"], r["block"]))
    return dict(
        start=start,
        end=end,
        generated=report["generated"],
        totals=summarize(totals),
        finalized=len(report["calls"]) - unfinished,
        unfinished=unfinished,
        pending_beds=pending,
        blocks=rows,
        corrections=db.scalar(
            select(func.count()).select_from(Correction).where(Correction.status == "pending")
        )
        if user.role == "super_admin"
        else None,
    )


@router.get("/attendance.xlsx")
def workbook(
    request: Request,
    report=Depends(attendance_report),
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    book = Workbook()
    sheet = book.active
    sheet.title = "Attendance"
    sheet.append(
        [
            "GGU Hostel Attendance",
            str(report["start"]),
            str(report["end"]),
            "Finalized only" if report["final_only"] else "Includes provisional",
        ]
    )
    sheet.append(["Rate includes late arrivals and excludes leave and pending entries."])
    sheet.append(
        [
            "Start (IST)",
            "Hostel",
            "Block",
            "State",
            "Entries",
            "Present",
            "Late",
            "Absent",
            "Leave",
            "Pending",
            "Rate (%)",
        ]
    )
    for cell in sheet[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="432070")
    for index, row in enumerate(report["calls"], 4):
        sheet.append(
            [
                row["starts_at"][:16].replace("T", " "),
                row["hostel"],
                row["block"],
                "Finalized" if row["finalized"] else "Provisional",
                row["entries"],
                *(row[k] for k in COUNTS),
                row["rate"],
            ]
        )
        for col in (2, 3):
            sheet.cell(index, col).data_type = "s"
    sheet.freeze_panes = "E4"
    sheet.auto_filter.ref = f"A3:K{sheet.max_row}"
    totals = report["totals"]
    sheet.append(["Total", None, None, None, totals["entries"], *(totals[k] for k in COUNTS), totals["rate"]])
    for column in "ABCDEFGHIJK":
        sheet.column_dimensions[column].width = 30 if column in "ABC" else 16
    out = BytesIO()
    book.save(out)
    audit(
        db,
        request,
        user,
        "attendance.export",
        "report",
        after={
            "start": str(report["start"]),
            "end": str(report["end"]),
            "final_only": report["final_only"],
            "calls": len(report["calls"]),
        },
    )
    db.commit()
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="attendance.xlsx"',
            "Cache-Control": "private, no-store",
        },
    )
