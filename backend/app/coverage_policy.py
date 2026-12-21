"""The server clock, never a client timer or a token, determines coverage."""

from sqlalchemy import and_, or_, select

from .models import Block, Coverage, CoverageCancellation, Hostel, now


def pending_at(stamp):
    return and_(
        Coverage.ends_at > stamp, Coverage.id.not_in(select(CoverageCancellation.coverage_id).correlate(None))
    )


def active_at(stamp):
    return and_(
        pending_at(stamp),
        Coverage.starts_at <= stamp,
        Coverage.hostel_id.in_(select(Hostel.id).where(Hostel.active).correlate(None)),
        or_(
            Coverage.block.is_(None),
            select(Block.id)
            .where(Block.hostel_id == Coverage.hostel_id, Block.code == Coverage.block, Block.active)
            .correlate(Coverage)
            .exists(),
        ),
    )


def active_for(db, uid):
    return list(
        db.scalars(
            select(Coverage).where(Coverage.warden_id == uid, active_at(now())).order_by(Coverage.ends_at)
        )
    )
