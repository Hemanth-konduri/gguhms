"""Generic Firebase notifications only. No identifiers or attendance data in payloads."""

import asyncio
import hashlib
import json
import logging
import re
from datetime import timedelta
from pathlib import Path
from threading import Lock

import requests
from cryptography.fernet import Fernet
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from sqlalchemy import delete, literal, select
from sqlalchemy.dialects.postgresql import insert

from .config import settings
from .db import SessionLocal
from .models import (
    Block,
    Device,
    Hostel,
    PushJob,
    PushTarget,
    RefreshToken,
    RollCall,
    RollMember,
    Student,
    User,
    now,
)

credentials = None
auth_lock = Lock()
GENERIC = {
    "en": "Open the app to check for updates.",
    "hi": "अपडेट देखने के लिए ऐप खोलें।",
    "te": "తాజా సమాచారం కోసం యాప్ తెరవండి.",
}


def initialize():
    global credentials
    if not settings.firebase_credentials:
        return
    Fernet(settings.push_key.encode())
    info = json.loads(Path(settings.firebase_credentials).read_text(encoding="utf-8"))
    if (
        info.get("type") != "service_account"
        or info.get("token_uri") != "https://oauth2.googleapis.com/token"
        or not re.fullmatch("[a-z][a-z0-9-]{4,28}[a-z0-9]", info.get("project_id", ""))
    ):
        raise RuntimeError("Check Firebase service account configuration")
    credentials = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/firebase.messaging"]
    )


def enabled():
    return credentials is not None


def set_target(db, session, body):
    token = body.token.encode()
    digest = hashlib.sha256(token).hexdigest()
    # Rebinding a shared phone removes the prior subscription and all its queued notices.
    db.execute(delete(PushTarget).where(PushTarget.digest == digest, PushTarget.session_id != session))
    values = dict(
        digest=digest,
        ciphertext=Fernet(settings.push_key.encode()).encrypt(session.bytes + token).decode(),
        language=body.language,
        reminders=body.reminders,
        results=body.results,
    )
    db.execute(
        insert(PushTarget)
        .values(session_id=session, **values)
        .on_conflict_do_update(index_elements=[PushTarget.session_id], set_=values)
    )


def queue(db, call_id, event, student_id=None):
    if not enabled():
        return
    stamp = now()
    q = (
        select(PushTarget.session_id, RollMember.call_id, literal(event), literal(stamp), literal(0))
        .select_from(PushTarget)
        .join(RefreshToken)
        .join(RollMember, RollMember.student_id == RefreshToken.user_id)
        .where(
            RollMember.call_id == call_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > stamp,
            PushTarget.reminders if event == "open" else PushTarget.results,
        )
    )
    if student_id:
        q = q.where(RollMember.student_id == student_id)
    db.execute(
        insert(PushJob)
        .from_select(["session_id", "call_id", "event", "due", "attempts"], q)
        .on_conflict_do_nothing()
    )


def send(token, language):
    with auth_lock:
        if not credentials.valid:
            credentials.refresh(Request())
        access = credentials.token
    result = requests.post(
        f"https://fcm.googleapis.com/v1/projects/{credentials.project_id}/messages:send",
        headers={"Authorization": "Bearer " + access},
        timeout=10,
        allow_redirects=False,
        json={
            "message": {
                "token": token,
                "notification": {"title": "GGU Hostels", "body": GENERIC[language]},
                "android": {"ttl": "60s", "notification": {"visibility": "PRIVATE"}},
                "apns": {"headers": {"apns-expiration": "0"}},
            }
        },
    )
    if result.status_code == 404 and any(
        d.get("errorCode") == "UNREGISTERED" for d in result.json().get("error", {}).get("details", [])
    ):
        return "remove"
    if result.status_code == 429 or result.status_code >= 500:
        return "retry"
    if result.status_code != 200:
        logging.getLogger(__name__).warning("FCM rejected a generic reminder (%s)", result.status_code)
    return "done"


def process():
    with SessionLocal() as db:
        stamp = now()
        job = db.scalar(
            select(PushJob)
            .where(PushJob.due <= stamp)
            .order_by(PushJob.due)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not job:
            return False
        key = (job.session_id, job.call_id, job.event)
        if job.attempts >= 3 or stamp - job.due > timedelta(hours=12):
            db.delete(job)
            db.commit()
            return True
        job.due = stamp + timedelta(minutes=3)
        job.attempts += 1
        db.commit()
        target = db.get(PushTarget, job.session_id)
        session = db.get(RefreshToken, job.session_id)
        call = db.get(RollCall, job.call_id)
        if not target or not session or not call:
            return True
        person = db.get(User, session.user_id)
        device = db.get(Device, session.device_id) if session.device_id else None
        resident = db.get(Student, session.user_id)
        block = db.get(Block, call.block_id)
        valid = (
            not session.revoked_at
            and session.expires_at > now()
            and person.status == "active"
            and person.role == "student"
            and device
            and device.student_id == session.user_id
            and device.status == "active"
            and resident
            and not resident.left_on
        )
        if not valid:
            db.delete(target)
            db.commit()
            return True
        allowed = target.results
        if job.event == "open":
            allowed = (
                target.reminders
                and not call.closed_at
                and call.ends_at > now()
                and block.active
                and db.get(Hostel, block.hostel_id).active
                and resident.block == block.code
                and resident.hostel_id == block.hostel_id
            )
        digest = target.digest
        db.commit()
        outcome = "done"
        if allowed:
            try:
                raw = Fernet(settings.push_key.encode()).decrypt(target.ciphertext.encode())
                if raw[:16] == job.session_id.bytes:
                    outcome = send(raw[16:].decode(), target.language)
            except Exception:
                outcome = "retry"
                logging.getLogger(__name__).warning("Push delivery unavailable")
        if outcome == "remove":
            db.execute(
                delete(PushTarget).where(PushTarget.session_id == job.session_id, PushTarget.digest == digest)
            )
        if outcome != "retry" or job.attempts >= 3:
            db.execute(
                delete(PushJob).where(
                    PushJob.session_id == key[0], PushJob.call_id == key[1], PushJob.event == key[2]
                )
            )
        db.commit()
        return True


def clean():
    with SessionLocal() as db:
        db.execute(
            delete(PushTarget).where(
                PushTarget.session_id.in_(
                    select(RefreshToken.id).where(
                        (RefreshToken.revoked_at.is_not(None)) | (RefreshToken.expires_at <= now())
                    )
                )
            )
        )
        db.commit()


async def run(stop):
    while not stop.is_set():
        try:
            await asyncio.to_thread(clean)
            for _ in range(40):
                if stop.is_set() or not any(
                    await asyncio.gather(*(asyncio.to_thread(process) for _ in range(4)))
                ):
                    break
        except Exception:
            logging.getLogger(__name__).error("Push processing interrupted")
        try:
            await asyncio.wait_for(stop.wait(), timeout=15)
        except asyncio.TimeoutError:
            pass
