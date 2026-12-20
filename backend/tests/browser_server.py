"""Launch the browser fixture on a dedicated, empty, migrated test database only."""

import os
import secrets

import uvicorn
from sqlalchemy.engine import make_url

url = make_url(os.environ["TEST_DATABASE_URL"])
if url.database != "hostel_test" or url.host != "127.0.0.1" or url.query:
    raise RuntimeError("Disposable local hostel_test required")
os.environ.update(
    DATABASE_URL=os.environ["TEST_DATABASE_URL"],
    APP_ENV="test",
    JWT_SECRET=secrets.token_urlsafe(48),
    OTP_SECRET=secrets.token_urlsafe(48),
    DEV_MODE="true",
    CORS_ORIGINS="http://127.0.0.1:5187",
)

from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402

if __name__ == "__main__":
    with SessionLocal.begin() as db:
        if db.query(User).count():
            raise RuntimeError("Use a fresh, empty test database")
        db.add(
            User(
                name="Asha Rao",
                role="super_admin",
                email="admin@test.edu",
                password_hash=hash_password("local-test-only"),
            )
        )
    uvicorn.run(app, host="127.0.0.1", port=8107)
