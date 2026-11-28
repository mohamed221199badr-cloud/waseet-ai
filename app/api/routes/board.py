"""Dashboard v2: the orders the Telegram bot actually creates (order_lines), plus a
daily summary, a customer list and confirm/reject for orders waiting on the cashier.

Read-mostly. Kitchen-type roles (no confirm and no report permission) get the same orders
without prices, totals or customer phone, matching the bot's kitchen notice."""

import uuid
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_business, require
from app import shifts as shift_svc
from app.audit import write_audit
from app.db import get_db
from app.models import Business, User
from app.models_orders import Customer, Order, OrderLine
from app.models_shifts import OrderCashierOverride, Shift
from app.permissions import Permission as P
from app.permissions import permissions_for_role

router = APIRouter(prefix="/board", tags=["board"])
CAIRO = ZoneInfo("Africa/Cairo")
MAX_ORDERS = 200


class LineOut(BaseModel):
    item: str
    variant: str
    quantity: str
    unit: str | None
    unit_price: str | None
    line_total: str | None


class OrderOut(BaseModel):
    id: str
    short_id: str
    status: str
    created_at: str          # Cairo local, "YYYY-MM-DD HH:MM"
    method: str              # delivery | pickup
    address: str
    customer_name: str
    customer_phone: str | None
    total: str | None
    lines: list[LineOut]
    rejection_reason: str | None
    cashier_id: str | None = None
    cashier_name: str | None = None      # None = no shift (UI shows "بدون وردية")
    cashier_source: str | None = None    # shift | manual | None


class CustomerOut(BaseModel):
    id: str
    name: str
    phone: str | None
    address: str | None
    orders: int
    spent: str
    last_order: str | None


class RejectIn(BaseModel):
    reason: str | None = None


def _can_see_money(user: User) -> bool:
    held = permissions_for_role(user.role)
    return P.ORDER_CONFIRM in held or P.REPORT_VIEW in held


def _num(d) -> str:
    """Quantities and money without exponent notation or trailing zeros."""
    s = format(Decimal(d).normalize(), "f")
    return s


def _local(dt: datetime) -> datetime:
    if dt.tzinfo is None:  # the DB stores naive UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(CAIRO)


def _day_range(day: str) -> tuple[datetime | None, datetime | None]:
    """Cairo-day bounds as naive UTC (how the DB stores times)."""
    if day == "all":
        return None, None
    today = datetime.now(CAIRO).date()
    d = today - timedelta(days=1) if day == "yesterday" else today
    start = datetime.combine(d, time.min, tzinfo=CAIRO)
    end = start + timedelta(days=1)
    return (start.astimezone(timezone.utc).replace(tzinfo=None),
            end.astimezone(timezone.utc).replace(tzinfo=None))


def _method(notes: str | None) -> tuple[str, str]:
    notes = notes or ""
    if notes.startswith("دليفري"):
        return "delivery", notes.split(" - ", 1)[1] if " - " in notes else ""
    return "pickup", ""


def _orders(db: Session, business_id: uuid.UUID, day: str, status: str | None):
    start, end = _day_range(day)
    q = select(Order).where(
        Order.business_id == business_id,
        Order.id.in_(select(OrderLine.order_id).where(OrderLine.business_id == business_id)))
    if status:
        q = q.where(Order.status == status)
    if start is not None:
        q = q.where(Order.created_at >= start, Order.created_at < end)
    return list(db.scalars(q.order_by(Order.created_at.desc()).limit(MAX_ORDERS)))


def _cashiers(db: Session, business_id: uuid.UUID, orders) -> dict:
    """order id -> (user id, display name, source) from shifts and manager overrides."""
    att = shift_svc.attribute(db, business_id, orders)
    ids = {u for u, _ in att.values() if u}
    names = {u.id: u.full_name for u in db.scalars(select(User).where(
        User.business_id == business_id, User.id.in_(ids)))} if ids else {}
    return {oid: (u, names.get(u), src) for oid, (u, src) in att.items()}


def _lines_by_order(db: Session, business_id: uuid.UUID, ids: list[uuid.UUID]):
    out: dict[uuid.UUID, list[OrderLine]] = {}
    if not ids:
        return out
    for ln in db.scalars(select(OrderLine).where(
            OrderLine.business_id == business_id, OrderLine.order_id.in_(ids))
            .order_by(OrderLine.created_at, OrderLine.id)):
        out.setdefault(ln.order_id, []).append(ln)
    return out


def _order_out(o: Order, lines: list[OrderLine], customer: Customer | None,
               money: bool, cashier: tuple | None = None) -> OrderOut:
    method, address = _method(o.notes)
    cid, cname, csrc = cashier or (None, None, None)
    return OrderOut(
        cashier_id=str(cid) if cid else None, cashier_name=cname, cashier_source=csrc,
        id=str(o.id), short_id=str(o.id)[:8], status=o.status,
        created_at=_local(o.created_at).strftime("%Y-%m-%d %H:%M"),
        method=method, address=address if money else "",
        customer_name=customer.name if customer else "-",
        customer_phone=(customer.phone if customer and money else None),
        total=_num(o.total) if money else None,
        lines=[LineOut(item=ln.item_name, variant=ln.variant_name,
                       quantity=_num(ln.quantity), unit=ln.unit_label,
                       unit_price=_num(ln.unit_price) if money else None,
                       line_total=_num(ln.line_total) if money else None) for ln in lines],
        rejection_reason=o.rejection_reason if money else None)


@router.get("/orders", response_model=list[OrderOut])
def board_orders(
    day: str = Query("today", pattern="^(today|yesterday|all)$"),
    status: str | None = Query(None, pattern="^(pending|confirmed|rejected)$"),
    user: User = Depends(require(P.ORDER_VIEW_ALL)),
    business: Business = Depends(get_business), db: Session = Depends(get_db),
):
    orders = _orders(db, business.id, day, status)
    lines = _lines_by_order(db, business.id, [o.id for o in orders])
    customers = {c.id: c for c in db.scalars(select(Customer).where(
        Customer.business_id == business.id,
        Customer.id.in_({o.customer_id for o in orders})))} if orders else {}
    money = _can_see_money(user)
    who = _cashiers(db, business.id, orders) if money else {}
    return [_order_out(o, lines.get(o.id, []), customers.get(o.customer_id), money,
                       who.get(o.id)) for o in orders]


@router.get("/summary")
def board_summary(
    day: str = Query("today", pattern="^(today|yesterday|all)$"),
    _: User = Depends(require(P.REPORT_VIEW)),
    business: Business = Depends(get_business), db: Session = Depends(get_db),
):
    """Confirmed orders only: count, revenue, pickup/delivery split, top items."""
    orders = _orders(db, business.id, day, "confirmed")
    lines = _lines_by_order(db, business.id, [o.id for o in orders])
    pending = len(_orders(db, business.id, day, "pending"))
    by_method = {"pickup": {"orders": 0, "total": Decimal(0)},
                 "delivery": {"orders": 0, "total": Decimal(0)}}
    items: dict[str, dict] = {}
    hours: dict[int, dict] = {}
    for o in orders:
        h = hours.setdefault(_local(o.created_at).hour,
                             {"hour": _local(o.created_at).hour, "orders": 0,
                              "revenue": Decimal(0)})
        h["orders"] += 1
        h["revenue"] += o.total
        m = _method(o.notes)[0]
        by_method[m]["orders"] += 1
        by_method[m]["total"] += o.total
        for ln in lines.get(o.id, []):
            row = items.setdefault(ln.item_name, {"item": ln.item_name, "qty": Decimal(0),
                                                  "total": Decimal(0)})
            row["qty"] += ln.quantity
            row["total"] += ln.line_total
    top = sorted(items.values(), key=lambda r: r["total"], reverse=True)[:10]
    by_cashier: dict[str, dict] = {}
    who = _cashiers(db, business.id, orders)
    no_shift = {"orders": 0, "total": Decimal(0)}
    for o in orders:
        cid, cname, _src = who[o.id]
        if cid is None:
            no_shift["orders"] += 1
            no_shift["total"] += o.total
            continue
        row = by_cashier.setdefault(str(cid), {"id": str(cid), "name": cname or "-",
                                               "orders": 0, "total": Decimal(0)})
        row["orders"] += 1
        row["total"] += o.total
    revenue = sum((o.total for o in orders), Decimal(0))
    return {
        "day": day, "orders": len(orders), "pending": pending, "revenue": _num(revenue),
        "average": _num(revenue / len(orders)) if orders else "0",
        "by_method": {k: {"orders": v["orders"], "total": _num(v["total"])}
                      for k, v in by_method.items()},
        "top_items": [{"item": r["item"], "qty": _num(r["qty"]), "total": _num(r["total"])}
                      for r in top],
        # confirmed orders per Cairo clock hour (only hours that had orders), for the charts
        "by_cashier": [{"id": r["id"], "name": r["name"], "orders": r["orders"],
                        "total": _num(r["total"])}
                       for r in sorted(by_cashier.values(), key=lambda r: -r["orders"])],
        "no_shift": {"orders": no_shift["orders"], "total": _num(no_shift["total"])},
        "by_hour": [{"hour": h["hour"], "orders": h["orders"], "revenue": _num(h["revenue"])}
                    for h in sorted(hours.values(), key=lambda r: r["hour"])],
    }


@router.get("/customers", response_model=list[CustomerOut])
def board_customers(
    _: User = Depends(require(P.CRM_VIEW)),
    business: Business = Depends(get_business), db: Session = Depends(get_db),
):
    stats = {r.customer_id: r for r in db.execute(
        select(Order.customer_id, func.count().label("n"),
               func.coalesce(func.sum(Order.total).filter(Order.status == "confirmed"), 0)
               .label("spent"), func.max(Order.created_at).label("last"))
        .where(Order.business_id == business.id, Order.status != "draft")
        .group_by(Order.customer_id))}
    out = []
    for c in db.scalars(select(Customer).where(Customer.business_id == business.id)
                        .order_by(Customer.name)):
        s = stats.get(c.id)
        out.append(CustomerOut(
            id=str(c.id), name=c.name, phone=c.phone, address=c.address,
            orders=s.n if s else 0, spent=_num(s.spent) if s else "0",
            last_order=_local(s.last).strftime("%Y-%m-%d %H:%M") if s and s.last else None))
    return out


def _decide(db: Session, business: Business, user: User, order_id: uuid.UUID,
            new_status: str, reason: str | None) -> dict:
    order = db.scalar(select(Order).where(
        Order.business_id == business.id, Order.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status != "pending":
        raise HTTPException(status_code=409, detail="الطلب مش في انتظار الاعتماد")
    order.status = new_status
    order.decided_at = datetime.now(timezone.utc)
    if new_status == "rejected":
        order.rejection_reason = (reason or "").strip()[:300] or None
    write_audit(db, business_id=business.id, actor_id=user.id, entity="order",
                entity_id=str(order.id),
                action="confirm" if new_status == "confirmed" else "reject",
                payload={"via": "dashboard", "by": str(user.id)})
    db.commit()
    return {"id": str(order.id), "status": order.status}


@router.post("/orders/{order_id}/confirm")
def board_confirm(order_id: uuid.UUID, user: User = Depends(require(P.ORDER_CONFIRM)),
                  business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return _decide(db, business, user, order_id, "confirmed", None)


@router.post("/orders/{order_id}/reject")
def board_reject(order_id: uuid.UUID, body: RejectIn | None = None,
                 user: User = Depends(require(P.ORDER_REJECT)),
                 business: Business = Depends(get_business), db: Session = Depends(get_db)):
    return _decide(db, business, user, order_id, "rejected", body.reason if body else None)



# ---- cashier shifts -------------------------------------------------------------------

class ShiftOut(BaseModel):
    id: str
    user_id: str
    cashier_name: str
    started_at: str
    ended_at: str | None
    end_reason: str | None
    open: bool


class CashierIn(BaseModel):
    user_id: uuid.UUID


@router.get("/shifts", response_model=list[ShiftOut])
def board_shifts(
    day: str = Query("today", pattern="^(today|yesterday|all)$"),
    _: User = Depends(require(P.REPORT_VIEW)),
    business: Business = Depends(get_business), db: Session = Depends(get_db),
):
    """Shifts that overlap the day (plus any still open), newest first."""
    start, end = _day_range(day)
    q = select(Shift, User.full_name).join(
        User, (User.business_id == Shift.business_id) & (User.id == Shift.user_id)
    ).where(Shift.business_id == business.id)
    if start is not None:
        q = q.where(Shift.started_at < end,
                    (Shift.ended_at.is_(None)) | (Shift.ended_at >= start))
    rows = db.execute(q.order_by(Shift.started_at.desc()).limit(100)).all()
    fmt = lambda d: _local(d).strftime("%Y-%m-%d %H:%M") if d else None  # noqa: E731
    return [ShiftOut(id=str(s.id), user_id=str(s.user_id), cashier_name=name,
                     started_at=fmt(s.started_at), ended_at=fmt(s.ended_at),
                     end_reason=s.end_reason, open=s.ended_at is None)
            for s, name in rows]


@router.post("/shifts/{shift_id}/end")
def board_end_shift(shift_id: uuid.UUID,
                    user: User = Depends(require(P.STAFF_MANAGE_LIMITED)),
                    business: Business = Depends(get_business),
                    db: Session = Depends(get_db)):
    """Manager closes a shift the cashier forgot to log out of."""
    s = db.scalar(select(Shift).where(
        Shift.business_id == business.id, Shift.id == shift_id).with_for_update())
    if s is None:
        raise HTTPException(status_code=404, detail="Shift not found")
    if s.ended_at is not None:
        raise HTTPException(status_code=409, detail="الوردية اتقفلت قبل كده")
    s.ended_at = datetime.now(timezone.utc).replace(tzinfo=None)
    s.end_reason = "manager"
    s.ended_by = user.id
    write_audit(db, business_id=business.id, actor_id=user.id, entity="shift",
                entity_id=str(s.id), action="end_by_manager",
                payload={"cashier": str(s.user_id), "by": str(user.id)})
    db.commit()
    return {"id": str(s.id), "open": False}


@router.get("/cashiers")
def board_cashiers(_: User = Depends(require(P.STAFF_MANAGE_LIMITED)),
                   business: Business = Depends(get_business),
                   db: Session = Depends(get_db)):
    """Active shift-role users, for the manager's change-cashier picker."""
    rows = db.scalars(select(User).where(
        User.business_id == business.id, User.role.in_(shift_svc.SHIFT_ROLES),
        User.is_active.is_(True)).order_by(User.full_name))
    return [{"id": str(u.id), "name": u.full_name} for u in rows]


@router.put("/orders/{order_id}/cashier")
def board_set_cashier(order_id: uuid.UUID, body: CashierIn,
                      user: User = Depends(require(P.STAFF_MANAGE_LIMITED)),
                      business: Business = Depends(get_business),
                      db: Session = Depends(get_db)):
    """Manager override of the cashier on one order (kept apart from the shift data)."""
    order = db.scalar(select(Order).where(
        Order.business_id == business.id, Order.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    target = db.scalar(select(User).where(
        User.business_id == business.id, User.id == body.user_id, User.is_active.is_(True),
        User.role.in_(shift_svc.SHIFT_ROLES)))
    if target is None:
        raise HTTPException(status_code=404, detail="Cashier not found")
    before = shift_svc.attribute(db, business.id, [order])[order.id]
    ov = db.scalar(select(OrderCashierOverride).where(
        OrderCashierOverride.business_id == business.id,
        OrderCashierOverride.order_id == order.id))
    if ov is None:
        db.add(OrderCashierOverride(business_id=business.id, order_id=order.id,
                                    user_id=target.id, set_by=user.id))
    else:
        ov.user_id, ov.set_by = target.id, user.id
        ov.set_at = datetime.now(timezone.utc).replace(tzinfo=None)
    write_audit(db, business_id=business.id, actor_id=user.id, entity="order",
                entity_id=str(order.id), action="set_cashier",
                payload={"from": str(before[0]) if before[0] else None,
                         "to": str(target.id), "by": str(user.id)})
    db.commit()
    return {"id": str(order.id), "cashier_id": str(target.id), "cashier_name": target.full_name,
            "cashier_source": "manual"}


@router.delete("/orders/{order_id}/cashier")
def board_clear_cashier(order_id: uuid.UUID,
                        user: User = Depends(require(P.STAFF_MANAGE_LIMITED)),
                        business: Business = Depends(get_business),
                        db: Session = Depends(get_db)):
    """Remove the manual override: the order goes back to its shift's cashier."""
    ov = db.scalar(select(OrderCashierOverride).where(
        OrderCashierOverride.business_id == business.id,
        OrderCashierOverride.order_id == order_id))
    if ov is None:
        raise HTTPException(status_code=404, detail="No override on this order")
    db.delete(ov)
    write_audit(db, business_id=business.id, actor_id=user.id, entity="order",
                entity_id=str(order_id), action="clear_cashier",
                payload={"by": str(user.id)})
    db.commit()
    return {"id": str(order_id), "cashier_source": None}
