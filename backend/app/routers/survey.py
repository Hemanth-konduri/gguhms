"""Phase 0 pilot survey.

Wardens walk each hostel with the app and record samples: inside rooms and
corridors, at each corner of the building, and a few metres outside the walls.
The report then answers, per hostel: how often would an honest student pass,
how often would someone outside pass, and which Wi-Fi access points to register.
"""

import io
import re
import uuid
from collections import defaultdict

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, check_hostel_access, err, require_roles
from ..geo import median, signed_edge_distance
from ..models import STAFF_ROLES, SURVEY_INSIDE, SURVEY_OUTSIDE, Hostel, SurveySample, User
from ..schemas import SurveySampleIn, SurveySampleOut

router = APIRouter(prefix="/survey", tags=["survey"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _normalise_bssid(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip().lower()
    # phones return this placeholder when they are not allowed to read the access point
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", value):
        return None
    return None if value in ("02:00:00:00:00:00", "00:00:00:00:00:00") else value


@router.post("/samples", response_model=SurveySampleOut, status_code=201)
def add_sample(
    body: SurveySampleIn,
    user: User = Depends(require_roles("super_admin", "warden")),
    db: Session = Depends(get_db),
):
    if db.get(Hostel, body.hostel_id) is None:
        raise err(400, "HOSTEL_UNKNOWN", "Hostel not found.")
    check_hostel_access(user, db, body.hostel_id)
    if body.place_type == "corner":
        if body.corner_no is None:
            raise err(
                400,
                "CORNER_NUMBER_REQUIRED",
                "Give the corner number (1, 2, 3 ... going around the building).",
            )
        if not body.readings:
            raise err(400, "NO_GPS_FIX", "A corner needs a GPS reading. Wait for a fix and record again.")
    readings = [r.model_dump(mode="json") for r in body.readings]
    bssid = _normalise_bssid(body.wifi_bssid)
    sample = SurveySample(
        hostel_id=body.hostel_id,
        recorded_by=user.id,
        place_type=body.place_type,
        corner_no=body.corner_no if body.place_type == "corner" else None,
        floor=body.floor,
        note=body.note,
        platform=body.platform,
        model=body.model,
        wifi_unknown=body.wifi_unknown or (body.wifi_connected and not bssid),
        wifi_connected=bool(body.wifi_connected and bssid and not body.wifi_unknown),
        wifi_ssid=(body.wifi_ssid or "").strip('"') or None,
        wifi_bssid=bssid,
        readings=readings,
        first_fix_ms=body.first_fix_ms,
    )
    if readings:
        sample.lat = median([r["lat"] for r in readings])
        sample.lng = median([r["lng"] for r in readings])
        sample.median_accuracy_m = round(median([r["accuracy_m"] for r in readings]), 1)
        sample.worst_accuracy_m = round(max(r["accuracy_m"] for r in readings), 1)
    db.add(sample)
    db.commit()
    return sample


def _samples(db: Session, user: User, hostel_id: uuid.UUID) -> list[SurveySample]:
    if db.get(Hostel, hostel_id) is None:
        raise err(404, "NOT_FOUND", "Hostel not found.")
    check_hostel_access(user, db, hostel_id)
    return list(
        db.scalars(
            select(SurveySample).where(SurveySample.hostel_id == hostel_id).order_by(SurveySample.created_at)
        )
    )


@router.get("/samples", response_model=list[SurveySampleOut])
def list_samples(
    hostel_id: uuid.UUID, user: User = Depends(require_roles(*STAFF_ROLES)), db: Session = Depends(get_db)
):
    return _samples(db, user, hostel_id)


@router.delete("/samples/{sample_id}")
def delete_sample(
    sample_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_roles("super_admin", "warden")),
    db: Session = Depends(get_db),
):
    """For samples recorded by mistake (wrong place type, wrong hostel)."""
    sample = db.get(SurveySample, sample_id)
    if sample is None:
        raise err(404, "NOT_FOUND", "Sample not found.")
    check_hostel_access(user, db, sample.hostel_id)
    audit(
        db,
        request,
        user,
        "survey.sample_deleted",
        "survey_sample",
        sample.id,
        before={"place_type": sample.place_type, "hostel_id": str(sample.hostel_id)},
    )
    db.delete(sample)
    db.commit()
    return {"ok": True}


def _share(flags: list[bool]) -> float | None:
    return round(sum(flags) / len(flags), 3) if flags else None


def build_report(samples: list[SurveySample], margin_m: float, max_accuracy_m: float) -> dict:
    original = len(samples)
    samples = [s for s in samples if not any(r.get("is_mock") for r in s.readings)]
    # Boundary = the latest sample recorded at each numbered corner, in corner order.
    corners: dict[int, SurveySample] = {}
    for s in samples:
        if s.place_type == "corner" and s.corner_no and s.lat is not None:
            corners[s.corner_no] = s
    polygon = [(corners[n].lat, corners[n].lng) for n in sorted(corners)]
    has_polygon = len(polygon) >= 3

    rows = []
    for s in samples:
        if s.place_type == "corner":
            continue
        has_fix = bool(s.readings)
        accuracy_ok = has_fix and all(r["accuracy_m"] <= max_accuracy_m for r in s.readings)
        standard = strict = None
        edge = None
        if has_polygon:
            if has_fix:
                dists = [signed_edge_distance((r["lat"], r["lng"]), polygon) for r in s.readings]
                edge = round(min(dists), 1)
                standard = accuracy_ok and all(d >= margin_m for d in dists)
                strict = standard and all(
                    d >= r["accuracy_m"] for d, r in zip(dists, s.readings, strict=True)
                )
            else:
                standard = strict = False  # no fix means GPS cannot pass here
        rows.append(
            {
                "s": s,
                "has_fix": has_fix,
                "accuracy_ok": accuracy_ok,
                "standard": standard,
                "strict": strict,
                "edge": edge,
            }
        )

    def summarise(group: list[dict]) -> dict:
        with_fix = [r for r in group if r["has_fix"]]
        fix_times = [r["s"].first_fix_ms for r in with_fix if r["s"].first_fix_ms is not None]
        gps_or_wifi = (
            [
                bool(r["standard"]) or r["s"].wifi_connected
                for r in group
                if not r["s"].wifi_unknown or r["standard"]
            ]
            if has_polygon
            else []
        )
        return {
            "samples": len(group),
            "gps_fix_share": _share([r["has_fix"] for r in group]),
            "median_accuracy_m": round(median([r["s"].median_accuracy_m for r in with_fix]), 1)
            if with_fix
            else None,
            "accuracy_ok_share": _share([r["accuracy_ok"] for r in group]),
            "median_first_fix_s": round(median(fix_times) / 1000, 1) if fix_times else None,
            "wifi_unknown": sum(r["s"].wifi_unknown for r in group),
            "wifi_share": _share([r["s"].wifi_connected for r in group if not r["s"].wifi_unknown]),
            "gps_standard_pass_share": _share([r["standard"] for r in group]) if has_polygon else None,
            "gps_strict_pass_share": _share([r["strict"] for r in group]) if has_polygon else None,
            "wifi_or_gps_pass_share": _share(gps_or_wifi) if has_polygon else None,
        }

    by_place = defaultdict(list)
    for r in rows:
        by_place[r["s"].place_type].append(r)
    order = list(SURVEY_INSIDE + SURVEY_OUTSIDE)
    inside = [r for r in rows if r["s"].place_type in SURVEY_INSIDE]
    outside = [r for r in rows if r["s"].place_type in SURVEY_OUTSIDE]

    aps: dict[str, dict] = {}
    for r in rows:
        s = r["s"]
        if s.wifi_connected and s.wifi_bssid:
            ap = aps.setdefault(
                s.wifi_bssid,
                {"bssid": s.wifi_bssid, "ssid": s.wifi_ssid, "inside_samples": 0, "outside_samples": 0},
            )
            ap["inside_samples" if s.place_type in SURVEY_INSIDE else "outside_samples"] += 1

    report = {
        "margin_m": margin_m,
        "max_accuracy_m": max_accuracy_m,
        "corners": [
            {
                "corner_no": n,
                "lat": corners[n].lat,
                "lng": corners[n].lng,
                "accuracy_m": corners[n].median_accuracy_m,
            }
            for n in sorted(corners)
        ],
        "has_boundary": has_polygon,
        "by_place": [{"place_type": p, **summarise(by_place[p])} for p in order if by_place[p]],
        "inside": summarise(inside),
        "outside": summarise(outside),
        "wifi_access_points": sorted(aps.values(), key=lambda a: -a["inside_samples"]),
        "points": [
            {
                "id": str(r["s"].id),
                "place_type": r["s"].place_type,
                "lat": r["s"].lat,
                "lng": r["s"].lng,
                "accuracy_m": r["s"].median_accuracy_m,
                "edge_distance_m": r["edge"],
                "wifi": r["s"].wifi_connected,
                "standard": r["standard"],
                "strict": r["strict"],
            }
            for r in rows
            if r["s"].lat is not None
        ],
    }
    report["mock_excluded"] = original - len(samples)
    report["findings"] = _findings(report, len(inside), len(outside))
    report["findings"].append(
        f"Excluded {original - len(samples)} simulated samples. Wi-Fi is unverified. Metadata unavailable for {sum(s.wifi_unknown for s in samples)} samples."
    )
    return report


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{round(x * 100)}%"


def _findings(report: dict, n_inside: int, n_outside: int) -> list[str]:
    """Plain-language reading of the numbers. Advice only; the admin decides."""
    out = []
    if n_inside < 30:
        out.append(
            f"Only {n_inside} inside samples so far. Aim for at least 30 per hostel, on every floor, before deciding."
        )
    if n_outside < 10:
        out.append(
            f"Only {n_outside} outside samples so far. Record at least 10 around the building at 5, 10 and 20 m."
        )
    if not report["has_boundary"]:
        out.append("Record the building corners (place type 'corner', numbered in order) to get pass rates.")
        return out
    ins, outs = report["inside"], report["outside"]
    if ins["samples"]:
        out.append(
            f"Honest students inside: GPS Standard rule passes {_pct(ins['gps_standard_pass_share'])}, "
            f"GPS Strict rule {_pct(ins['gps_strict_pass_share'])}, observed on Wi-Fi {_pct(ins['wifi_share'])}, "
            f"Wi-Fi or GPS {_pct(ins['wifi_or_gps_pass_share'])}."
        )
        if (ins["wifi_or_gps_pass_share"] or 0) < 0.9:
            out.append(
                "Fewer than 90% of inside spots would pass even with Wi-Fi or GPS. "
                "Add attendance spots, improve Wi-Fi coverage, or reduce the margin."
            )
        if (ins["gps_strict_pass_share"] or 0) < 0.9:
            out.append(
                "The Strict GPS rule would reject too many honest students here; use the Standard rule."
            )
    if outs["samples"]:
        out.append(
            f"People outside the building: GPS Standard rule wrongly passes {_pct(outs['gps_standard_pass_share'])}, "
            f"still observed on Wi-Fi {_pct(outs['wifi_share'])}."
        )
        if (outs["wifi_share"] or 0) > 0.3:
            out.append("Wi-Fi observed outside. Review each access point separately.")
    return out


@router.get("/report")
def report(
    hostel_id: uuid.UUID,
    margin_m: float = Query(default=8, ge=0, le=50),
    max_accuracy_m: float = Query(default=15, ge=1, le=100),
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    """Change margin_m and max_accuracy_m to see how other thresholds would have performed."""
    return build_report(_samples(db, user, hostel_id), margin_m, max_accuracy_m)


@router.get("/export.xlsx")
def export(
    hostel_id: uuid.UUID,
    margin_m: float = Query(default=8, ge=0, le=50),
    max_accuracy_m: float = Query(default=15, ge=1, le=100),
    user: User = Depends(require_roles(*STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    hostel = db.get(Hostel, hostel_id)
    samples = _samples(db, user, hostel_id)
    rep = build_report(samples, margin_m, max_accuracy_m)
    bold = Font(bold=True)
    wb = Workbook()

    ws = wb.active
    ws.title = "Summary"
    ws.append([f"Pilot survey: {hostel.name}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Margin {margin_m} m, accuracy limit {max_accuracy_m} m"])
    ws.append([])
    for line in rep["findings"]:
        ws.append([line])
    ws.append([])
    head = [
        "Place",
        "Samples",
        "GPS fix %",
        "Median accuracy (m)",
        "Accuracy within limit %",
        "Median first fix (s)",
        "Observed Wi-Fi %",
        "GPS Standard pass %",
        "GPS Strict pass %",
        "Wi-Fi or GPS pass %",
    ]
    ws.append(head)
    for c in ws[ws.max_row]:
        c.font = bold
    keys = [
        "gps_fix_share",
        "median_accuracy_m",
        "accuracy_ok_share",
        "median_first_fix_s",
        "wifi_share",
        "gps_standard_pass_share",
        "gps_strict_pass_share",
        "wifi_or_gps_pass_share",
    ]
    pct_keys = {k for k in keys if k.endswith("_share")}

    def cells(label: str, d: dict) -> list:
        return [label, d["samples"]] + [
            (round(d[k] * 100) if k in pct_keys and d[k] is not None else d[k]) for k in keys
        ]

    for row in rep["by_place"]:
        ws.append(cells(row["place_type"], row))
    ws.append(cells("ALL INSIDE", rep["inside"]))
    ws.append(cells("ALL OUTSIDE", rep["outside"]))
    ws.column_dimensions["A"].width = 24

    ws2 = wb.create_sheet("Wi-Fi access points")
    ws2.append(["BSSID", "Network name", "Inside samples", "Outside samples"])
    for c in ws2[1]:
        c.font = bold
    for ap in rep["wifi_access_points"]:
        ws2.append([ap["bssid"], ap["ssid"], ap["inside_samples"], ap["outside_samples"]])

    ws3 = wb.create_sheet("Corners")
    ws3.append(["Corner", "Latitude", "Longitude", "Accuracy (m)"])
    for c in ws3[1]:
        c.font = bold
    for corner in rep["corners"]:
        ws3.append([corner["corner_no"], corner["lat"], corner["lng"], corner["accuracy_m"]])

    ws4 = wb.create_sheet("Samples")
    ws4.append(
        [
            "Recorded at (UTC)",
            "Place",
            "Corner",
            "Floor",
            "Note",
            "Phone",
            "Latitude",
            "Longitude",
            "Median accuracy (m)",
            "Worst accuracy (m)",
            "First fix (s)",
            "Readings",
            "Wi-Fi connected",
            "Network name",
            "BSSID",
            "Distance inside boundary (m)",
            "GPS Standard",
            "GPS Strict",
            "Simulated (excluded)",
        ]
    )
    for c in ws4[1]:
        c.font = bold
    by_id = {p["id"]: p for p in rep["points"]}
    yes_no = {True: "pass", False: "fail", None: ""}
    for s in samples:
        p = by_id.get(str(s.id), {})
        ws4.append(
            [
                s.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                s.place_type,
                s.corner_no,
                s.floor,
                s.note,
                f"{s.platform or ''} {s.model or ''}".strip(),
                s.lat,
                s.lng,
                s.median_accuracy_m,
                s.worst_accuracy_m,
                round(s.first_fix_ms / 1000, 1) if s.first_fix_ms is not None else None,
                len(s.readings),
                "unknown" if s.wifi_unknown else ("yes" if s.wifi_connected else "no"),
                s.wifi_ssid,
                s.wifi_bssid,
                p.get("edge_distance_m"),
                yes_no[p.get("standard")],
                yes_no[p.get("strict")],
                any(r.get("is_mock") for r in s.readings),
            ]
        )

    for sheet in wb:
        for row in sheet:
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="survey_{hostel.id}.xlsx"'},
    )
