"""Shift bookkeeping and read-time attribution of orders to cashiers.

Rules (agreed with the owner): a shift is a cashier's login to logout; if two shifts
cover an order's time, the most recently started one wins; a manager can end a forgotten
shift and can override the cashier of a single order (stored separately, audited)."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User
from app.models_shifts import OrderCashierOverride, Shift

SHIFT_ROLES = ("cashier",)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def open_shift(db: Session, user: User) -> Shift | None:
    """Called at login. Closes the user's own stale open shift, then opens a new one.
    Only shift roles (cashiers) get shifts; no commit here, the caller commits."""
    if user.role not in SHIFT_ROLES:
        return None
    now = _now()
    end_open_shifts(db, user.business_id, user.id, reason="relogin", now=now)
    shift = Shift(business_id=user.business_id, user_id=user.id, started_at=now)
    db.add(shift)
    db.flush()
    return shift


def end_open_shifts(db: Session, business_id: uuid.UUID, user_id: uuid.UUID, *,
                    reason: str, ended_by: uuid.UUID | None = None,
                    now: datetime | None = None) -> int:
    now = now or _now()
    rows = db.scalars(select(Shift).where(
        Shift.business_id == business_id, Shift.user_id == user_id,
        Shift.ended_at.is_(None)).with_for_update()).all()
    for s in rows:
        s.ended_at = now
        s.end_reason = reason
        s.ended_by = ended_by
    db.flush()
    return len(rows)


def shift_for(shifts: list[Shift], at: datetime) -> Shift | None:
    """The shift covering `at`; the most recently started wins when several do."""
    best = None
    for s in shifts:
        if s.started_at <= at and (s.ended_at is None or at < s.ended_at):
            if best is None or s.started_at > best.started_at:
                best = s
    return best


def attribute(db: Session, business_id: uuid.UUID, orders) -> dict[uuid.UUID, tuple[uuid.UUID | None, str | None]]:
    """order id -> (cashier user id or None, source) where source is 'manual', 'shift'
    or None (no shift)."""
    if not orders:
        return {}
    earliest = min(o.created_at for o in orders)
    shifts = list(db.scalars(select(Shift).where(
        Shift.business_id == business_id,
        (Shift.ended_at.is_(None)) | (Shift.ended_at > earliest))))
    overrides = {o.order_id: o.user_id for o in db.scalars(select(OrderCashierOverride).where(
        OrderCashierOverride.business_id == business_id,
        OrderCashierOverride.order_id.in_([o.id for o in orders])))}
    out = {}
    for o in orders:
        if o.id in overrides:
            out[o.id] = (overrides[o.id], "manual")
            continue
        s = shift_for(shifts, o.created_at)
        out[o.id] = (s.user_id, "shift") if s else (None, None)
    return out
