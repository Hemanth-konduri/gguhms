from sqlalchemy import delete, select

from .models import FaceChallenge, FaceTemplate, IdentityReview, now


def clear_identity(db, student, leaving=False):
    sid = student.user_id
    for table in (FaceChallenge, FaceTemplate):
        db.execute(delete(table).where(table.student_id == sid))
    if student.marking_mode == "biometric":
        student.marking_mode = "manual"
    pending = db.scalar(select(IdentityReview).filter_by(student_id=sid, status="pending"))
    if pending and (pending.kind == "enrollment" or leaving):
        pending.status = "cancelled"
        pending.decided_at = now()
