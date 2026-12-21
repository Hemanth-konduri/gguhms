"""Same-origin hosted admin and API. Never expose a development server."""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

if os.environ.get("APP_ENV") != "production" or os.getenv("DEV_MODE", "false").lower() != "false":
    raise RuntimeError("Hosted service requires production settings")

if os.getenv("RENDER_EXTERNAL_URL") and not os.getenv("CORS_ORIGINS"):
    os.environ["CORS_ORIGINS"] = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")

if os.getenv("DATABASE_URL"):
    from app.main import app
else:
    # Deliberately omit all business routes and database access during setup.
    app = FastAPI(openapi_url=None)

    @app.get("/health")
    def health():
        return {"status": "setup"}

    @app.get("/api/v1/sign-in-status")
    def unavailable():
        return JSONResponse({"available": False}, headers={"Cache-Control": "no-store"})

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def setup(path: str):
        return JSONResponse(
            {"detail": {"code": "SETUP", "message": "Service setup in progress."}}, status_code=503
        )


@app.middleware("http")
async def headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'"
    )
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Permissions-Policy"] = "camera=(), microphone=()"
    if request.url.path in ("/", "/index.html", "/health") or request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent.parent / "admin" / "dist", html=True))
