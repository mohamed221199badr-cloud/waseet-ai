"""Cashier shifts: login opens, logout closes, overlap rule, no-shift orders, manager end
and per-order override (audited), summary by cashier, tenancy."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import AuditEvent, Business, User
from app.models_orders import Order
from app.models_shifts import OrderCashierOverride, Shift
from app.shifts import shift_for
from tests.conftest import TEST_PASSWORD
from tests.conftest import test_password_hash as _pw_hash
from tests.test_board import B, _hdr, _order, _staff  # noqa: F401
from tests.test_menu_buttons_v18 import linked, menu  # noqa: F401
from tests.test_intake import shop  # noqa: F401
from tests.test_migrations import _alembic, scratch_url  # noqa: F401

T0 = datetime(2026, 11, 28, 8, 0)


def _s(start_h, end_h=None, uid="x"):
    return Shift(user_id=uid, started_at=T0 + timedelta(hours=start_h),
                 ended_at=None if end_h is None else T0 + timedelta(hours=end_h))


def test_shift_window_is_start_inclusive_end_exclusive():
    s = [_s(0, 4)]
    assert shift_for(s, T0) is s[0]
    assert shift_for(s, T0 + timedelta(hours=4)) is None
    assert shift_for(s, T0 - timedelta(minutes=1)) is None


def test_open_shift_covers_until_ended():
    s = [_s(0)]
    assert shift_for(s, T0 + timedelta(days=3)) is s[0]


def test_overlap_most_recent_login_wins():
    a, b = _s(0, None, "a"), _s(2, None, "b")
    assert shift_for([a, b], T0 + timedelta(hours=1)) is a
    assert shift_for([a, b], T0 + timedelta(hours=3)) is b


def _cashier(db, linked, name="أحمد سمير", email="ahmed@beit-lahma.example"):  # noqa: F811
    u = User(business_id=linked["ids"]["a"], full_name=name, email=email, role="cashier",
             password_hash=_pw_hash())
    db.add(u)
    db.commit()
    return u


def _login(client, db, user):
    slug = db.scalar(select(Business.slug).where(Business.id == user.business_id))
    r = client.post("/api/v1/auth/login", json={
        "business_slug": slug, "email": user.email, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


def _own(db, linked, which="a"):
    """Owner token. (tests.helpers.auth_headers picks an arbitrary user, which can be a
    cashier once this module adds some.)"""
    u = db.scalar(select(User).where(User.business_id == linked["ids"][which],
                                     User.role == "owner"))
    return _hdr(u)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def test_login_opens_and_logout_closes_a_cashier_shift(client, db_session, linked, menu):  # noqa: F811
    c = _cashier(db_session, linked)
    tok = _login(client, db_session, c)
    rows = db_session.scalars(select(Shift).where(Shift.user_id == c.id)).all()
    assert len(rows) == 1 and rows[0].ended_at is None
    # refreshing the token does not open another shift
    tok = client.post("/api/v1/auth/refresh", json={"refresh_token": tok["refresh_token"]}).json()
    db_session.expire_all()
    assert len(db_session.scalars(select(Shift).where(Shift.user_id == c.id)).all()) == 1
    assert client.post("/api/v1/auth/logout",
                       json={"refresh_token": tok["refresh_token"]}).status_code == 204
    db_session.expire_all()
    s = db_session.scalar(select(Shift).where(Shift.user_id == c.id))
    assert s.ended_at is not None and s.end_reason == "logout"


def test_login_again_closes_the_old_shift_of_the_same_cashier(client, db_session, linked, menu):  # noqa: F811
    c = _cashier(db_session, linked)
    _login(client, db_session, c)
    _login(client, db_session, c)
    db_session.expire_all()
    rows = db_session.scalars(select(Shift).where(Shift.user_id == c.id)
                              .order_by(Shift.started_at)).all()
    assert [r.end_reason for r in rows] == ["relogin", None]


def test_non_cashier_login_does_not_open_a_shift(client, db_session, linked, menu):  # noqa: F811
    m = _staff(db_session, linked, "manager")
    _login(client, db_session, m)
    assert db_session.scalars(select(Shift)).all() == []


def test_order_gets_the_on_shift_cashier_or_no_shift(client, db_session, linked, menu):  # noqa: F811
    c = _cashier(db_session, linked)
    _order(db_session, menu)                      # nobody logged in yet
    o = db_session.scalar(select(Order))
    hdr = _own(db_session, linked)
    got = client.get(f"{B}/orders", headers=hdr).json()[0]
    assert got["cashier_name"] is None and got["cashier_source"] is None
    db_session.add(Shift(business_id=c.business_id, user_id=c.id,
                         started_at=o.created_at - timedelta(minutes=5)))
    db_session.commit()
    got = client.get(f"{B}/orders", headers=hdr).json()[0]
    assert got["cashier_name"] == "أحمد سمير" and got["cashier_source"] == "shift"
    s = client.get(f"{B}/summary", headers=hdr).json()
    assert "by_cashier" in s, s
    assert s["by_cashier"][0]["name"] == "أحمد سمير" and s["by_cashier"][0]["orders"] == 1
    assert s["no_shift"]["orders"] == 0


def test_summary_counts_no_shift_orders(client, db_session, linked, menu):  # noqa: F811
    _order(db_session, menu)
    s = client.get(f"{B}/summary", headers=_own(db_session, linked)).json()
    assert s["by_cashier"] == [] and s["no_shift"]["orders"] == 1


def test_manager_ends_forgotten_shift_and_later_orders_have_no_cashier(client, db_session, linked, menu):  # noqa: F811
    c = _cashier(db_session, linked)
    mgr = _staff(db_session, linked, "manager")
    s = Shift(business_id=c.business_id, user_id=c.id, started_at=_now() - timedelta(hours=10))
    db_session.add(s)
    db_session.commit()
    r = client.post(f"{B}/shifts/{s.id}/end", headers=_hdr(mgr))
    assert r.status_code == 200
    db_session.expire_all()
    s = db_session.get(Shift, s.id)
    assert s.end_reason == "manager" and s.ended_by == mgr.id
    assert client.post(f"{B}/shifts/{s.id}/end", headers=_hdr(mgr)).status_code == 409
    _order(db_session, menu)
    got = client.get(f"{B}/orders", headers=_hdr(mgr)).json()[0]
    assert got["cashier_name"] is None
    assert db_session.scalar(select(AuditEvent).where(AuditEvent.action == "end_by_manager"))


def test_cashier_cannot_end_shifts_or_override(client, db_session, linked, menu):  # noqa: F811
    c = _cashier(db_session, linked)
    s = Shift(business_id=c.business_id, user_id=c.id, started_at=_now())
    db_session.add(s)
    db_session.commit()
    _order(db_session, menu)
    oid = str(db_session.scalar(select(Order.id)))
    assert client.post(f"{B}/shifts/{s.id}/end", headers=_hdr(c)).status_code == 403
    assert client.put(f"{B}/orders/{oid}/cashier", json={"user_id": str(c.id)},
                      headers=_hdr(c)).status_code == 403
    assert client.get(f"{B}/shifts", headers=_hdr(c)).status_code == 403


def test_manager_override_is_stored_separately_audited_and_clearable(client, db_session, linked, menu):  # noqa: F811
    a = _cashier(db_session, linked)
    b = _cashier(db_session, linked, "منى حسن", "mona@beit-lahma.example")
    mgr = _staff(db_session, linked, "manager")
    _order(db_session, menu)
    o = db_session.scalar(select(Order))
    db_session.add(Shift(business_id=a.business_id, user_id=a.id,
                         started_at=o.created_at - timedelta(minutes=1)))
    db_session.commit()
    r = client.put(f"{B}/orders/{o.id}/cashier", json={"user_id": str(b.id)}, headers=_hdr(mgr))
    assert r.status_code == 200 and r.json()["cashier_name"] == "منى حسن"
    got = client.get(f"{B}/orders", headers=_hdr(mgr)).json()[0]
    assert got["cashier_name"] == "منى حسن" and got["cashier_source"] == "manual"
    s = client.get(f"{B}/summary", headers=_hdr(mgr)).json()
    assert [r["name"] for r in s["by_cashier"]] == ["منى حسن"]
    # the shift data itself is untouched
    db_session.expire_all()
    assert db_session.scalar(select(Shift).where(Shift.user_id == a.id)).ended_at is None
    ev = db_session.scalar(select(AuditEvent).where(AuditEvent.action == "set_cashier"))
    assert ev.payload["to"] == str(b.id) and ev.payload["from"] == str(a.id)
    # clearing goes back to the shift's cashier
    assert client.delete(f"{B}/orders/{o.id}/cashier", headers=_hdr(mgr)).status_code == 200
    got = client.get(f"{B}/orders", headers=_hdr(mgr)).json()[0]
    assert got["cashier_name"] == "أحمد سمير" and got["cashier_source"] == "shift"
    assert db_session.scalars(select(OrderCashierOverride)).all() == []


def test_override_rejects_non_cashier_and_other_business(client, db_session, linked, menu):  # noqa: F811
    mgr = _staff(db_session, linked, "manager")
    _order(db_session, menu)
    oid = db_session.scalar(select(Order.id))
    r = client.put(f"{B}/orders/{oid}/cashier", json={"user_id": str(mgr.id)}, headers=_hdr(mgr))
    assert r.status_code == 404
    other = _own(db_session, linked, "b")
    assert client.get(f"{B}/shifts", headers=other).json() == []


def test_shifts_list_marks_open_and_closed(client, db_session, linked, menu):  # noqa: F811
    c = _cashier(db_session, linked)
    now = _now()
    db_session.add_all([
        Shift(business_id=c.business_id, user_id=c.id, started_at=now - timedelta(hours=3),
              ended_at=now - timedelta(hours=1), end_reason="logout"),
        Shift(business_id=c.business_id, user_id=c.id, started_at=now - timedelta(minutes=30)),
    ])
    db_session.commit()
    rows = client.get(f"{B}/shifts?day=all", headers=_own(db_session, linked)).json()
    assert [r["open"] for r in rows] == [True, False]
    assert rows[0]["cashier_name"] == "أحمد سمير"
