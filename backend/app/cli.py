"""Create the first super admin:

python -m app.cli create-admin --name "Admin" --email admin@university.edu
"""

import argparse
import asyncio
import logging
import sys
from datetime import timedelta
from getpass import getpass

from sqlalchemy import delete, func, select

from .db import SessionLocal
from .models import (
    AuditLog,
    AuthLimit,
    DeviceChangeRequest,
    EmailChange,
    FaceChallenge,
    LocationChallenge,
    OtpCode,
    RefreshToken,
    User,
    now,
)
from .security import hash_password


def purge_transient():
    with SessionLocal.begin() as db:
        stamp = now()
        db.execute(delete(EmailChange).where(EmailChange.expires <= stamp))
        db.execute(delete(OtpCode).where(OtpCode.expires_at <= stamp))
        db.execute(delete(AuthLimit).where(AuthLimit.started <= stamp - timedelta(minutes=15)))
        db.execute(delete(RefreshToken).where(RefreshToken.expires_at <= stamp))
        for challenge in (LocationChallenge, FaceChallenge):
            db.execute(delete(challenge).where(challenge.issued_at < stamp - timedelta(seconds=90)))


async def run_cleanup(stop):
    while not stop.is_set():
        try:
            await asyncio.to_thread(purge_transient)
        except Exception:
            logging.getLogger(__name__).error("Expired session data cleanup interrupted")
        try:
            await asyncio.wait_for(stop.wait(), timeout=3600)
        except asyncio.TimeoutError:
            pass


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("purge-expired")
    p = sub.add_parser("create-admin")
    p.add_argument("--name", required=True)
    p.add_argument("--email", required=True)

    args = parser.parse_args()

    if args.command == "purge-expired":
        purge_transient()
        with SessionLocal.begin() as db:
            stamp = now()
            db.execute(
                delete(DeviceChangeRequest).where(
                    DeviceChangeRequest.created_at <= stamp - timedelta(days=30)
                )
            )
        return
    args.password = getpass("New password: ")
    if args.password != getpass("Confirm password: "):
        sys.exit("Passwords differ.")
    if not 10 <= len(args.password) <= 128:
        sys.exit("Password must be at least 10 characters.")
    with SessionLocal() as db:
        email = args.email.lower()
        if db.scalar(select(User).where(func.lower(User.email) == email)):
            sys.exit("A user with this email already exists.")
        user = User(
            role="super_admin", name=args.name, email=email, password_hash=hash_password(args.password)
        )
        db.add(user)
        db.flush()
        db.add(
            AuditLog(
                actor_id=None,
                action="staff.created",
                entity="user",
                entity_id=str(user.id),
                after={"role": "super_admin", "via": "cli"},
            )
        )
        db.commit()
        print(f"Super admin created: {email}")


if __name__ == "__main__":
    main()
