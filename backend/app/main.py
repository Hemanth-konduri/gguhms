import asyncio
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import push
from .absence import run
from .cli import run_cleanup
from .config import settings
from .db import engine
from .readiness import check_cloud_grants, check_hosted_url, database_ready
from .routers import (
    absence_mail,
    administration,
    attendance,
    audit_log,
    auth,
    biometrics,
    coverage,
    devices,
    gate,
    hostels,
    leaves,
    location,
    reports,
    roll_calls,
    rooms,
    staff,
    student_calendar,
    students,
    survey,
)

settings.validate()


@asynccontextmanager
async def lifespan(app):
    if settings.biometrics_enabled:
        from .face import validate_setup

        validate_setup()
    if settings.environment == "production":
        cloud = check_hosted_url(settings.database_url)
        with engine.connect() as connection:
            if not database_ready(connection):
                raise RuntimeError("Unexpected database schema revision")
            if cloud:
                check_cloud_grants(connection)
            unsafe = connection.scalar(
                text("""
                SELECT has_schema_privilege('public','CREATE')
                    OR has_any_column_privilege('audit_log','UPDATE')
                    OR has_table_privilege('audit_log','UPDATE,DELETE,TRUNCATE')
                    OR has_column_privilege('device_change_requests','public_key','UPDATE')
                    OR has_column_privilege('identity_reviews','student_id','UPDATE')
                    OR has_column_privilege('identity_reviews','kind','UPDATE')
                    OR has_table_privilege('identity_reviews','DELETE,TRUNCATE')
                    OR has_any_column_privilege('face_templates','UPDATE')
                    OR has_any_column_privilege('roll_members','UPDATE')
                    OR has_any_column_privilege('absence_policies','UPDATE')
                    OR EXISTS (
                        SELECT FROM (VALUES ('roll_calls'), ('roll_members'), ('attendance_proofs'),
                          ('attendance_records'), ('attendance_corrections'), ('absence_policies'),
                          ('absence_mail'), ('absence_guardians')) AS t(tbl)
                        WHERE has_table_privilege(tbl,'DELETE,TRUNCATE,TRIGGER')
                           OR NOT has_table_privilege(tbl,'SELECT')
                           OR NOT has_table_privilege(tbl,'INSERT')
                    )
                    OR EXISTS (
                        SELECT FROM (VALUES ('attendance_records','student_id'), ('attendance_records','call_id'),
                          ('attendance_corrections','reason'), ('attendance_corrections','revision'),
                          ('attendance_corrections','student_id'), ('attendance_corrections','call_id'),
                          ('roll_calls','block_id'), ('roll_calls','starts_at'), ('roll_calls','ends_at'),
                          ('absence_mail','recipient_id'), ('absence_mail','fingerprint')) AS c(tbl,col)
                        WHERE has_column_privilege(tbl,col,'UPDATE')
                    )
                    OR NOT has_table_privilege('audit_log','INSERT')
                    OR NOT has_table_privilege('placement_events','SELECT')
                    OR has_table_privilege('placement_events','DELETE,TRUNCATE')
                    OR has_any_column_privilege('placement_events','INSERT,UPDATE')
                    OR EXISTS (
                        SELECT 1 FROM (VALUES ('face_consents'), ('warden_coverage'), ('coverage_cancellations'), ('block_location_rules'), ('location_rules')) AS t(tbl)
                        WHERE has_table_privilege(tbl,'DELETE,TRUNCATE')
                           OR has_any_column_privilege(tbl,'UPDATE')
                           OR NOT has_table_privilege(tbl,'SELECT')
                           OR NOT has_table_privilege(tbl,'INSERT')
                    )
            """)
            )
            if unsafe:
                raise RuntimeError("Use a restricted application database login with runtime-grants.sql")
    stop = asyncio.Event()
    tasks = []
    if settings.environment == "production" and not settings.dev_mode:
        push.initialize()
        tasks.append(asyncio.create_task(run_cleanup(stop)))
        if push.enabled():
            tasks.append(asyncio.create_task(push.run(stop)))
        if settings.mail_provider != "disabled":
            tasks.append(asyncio.create_task(run(stop)))
    try:
        yield
    finally:
        stop.set()
        await asyncio.gather(*tasks)


app = FastAPI(
    lifespan=lifespan,
    title="Hostel Attendance API",
    version="0.2.0",
    openapi_url=None if settings.environment == "production" else "/openapi.json",
)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(
        {"detail": [{"loc": e["loc"], "msg": "Invalid field"} for e in exc.errors()]}, status_code=422
    )


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse({"detail": {"code": "CONFLICT", "message": "Record conflict."}}, status_code=409)


@app.middleware("http")
async def guard(request, call_next):
    response = await guarded_response(request, call_next)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if settings.environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


async def guarded_response(request, call_next):
    if settings.environment == "production" and request.url.scheme != "https":
        return JSONResponse({"detail": "HTTPS required"}, status_code=400)
    if settings.mail_provider == "disabled" and request.url.path.startswith("/api/v1/auth/otp/"):
        return JSONResponse(
            {
                "detail": {
                    "code": "MAIL_UNAVAILABLE",
                    "message": "Sign-in is paused until email delivery is configured.",
                }
            },
            status_code=503,
        )
    if request.method in ("PATCH", "POST", "PUT"):
        limit = 11 * 1024 * 1024 if request.url.path.endswith("/students/import") else 65536
        if settings.biometrics_enabled and request.url.path == "/api/v1/biometrics/capture":
            limit = 1800000
        size = request.headers.get("content-length", "")
        if (
            not size.isdecimal()
            or len(size) > 10
            or "transfer-encoding" in request.headers
            or int(size) > limit
        ):
            return JSONResponse({"detail": "Invalid request length"}, status_code=413)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Hostel-Client"],
)

api = APIRouter(prefix="/api/v1")
for module in (
    absence_mail,
    administration,
    attendance,
    reports,
    auth,
    roll_calls,
    biometrics,
    coverage,
    gate,
    hostels,
    leaves,
    rooms,
    staff,
    student_calendar,
    students,
    devices,
    audit_log,
    survey,
    location,
):
    api.include_router(module.router)
app.include_router(api)


@app.get("/api/v1/sign-in-status")
def sign_in_status():
    return {"available": settings.mail_provider != "disabled"}


@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            if database_ready(conn):
                return {"status": "ok"}
    except SQLAlchemyError:
        pass
    return JSONResponse({"status": "unavailable"}, status_code=503)
