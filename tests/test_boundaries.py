"""Auth, permission, tenancy and bad-input boundaries of the dashboard API."""

import uuid

import pytest
from sqlalchemy import select

from app.models import User
from app.models_orders import Order
from app.models_shifts import Shift
from tests.conftest import test_password_hash as _pw_hash
from tests.test_board import B, _hdr, _order
from tests.test_intake import shop  # noqa: F401
from tests.test_menu_buttons_v18 import linked, menu  # noqa: F401


def _u(db, linked, role, email, which="a"):  # noqa: F811
    u = User(business_id=linked["ids"][which], full_name=role, email=email, role=role,
             password_hash=_pw_hash())
    db.add(u)
    db.commit()
    return u


NEW_ROUTES = [("get", "/shifts"), ("get", "/cashiers"),
              ("post", f"/shifts/{uuid.uuid4()}/end"),
              ("put", f"/orders/{uuid.uuid4()}/cashier"),
              ("delete", f"/orders/{uuid.uuid4()}/cashier")]


@pytest.mark.parametrize("method,path", NEW_ROUTES)
def test_new_routes_need_a_login(client, method, path):
    r = getattr(client, method)(B + path, **({"json": {"user_id": str(uuid.uuid4())}}
                                              if method == "put" else {}))
    assert r.status_code in (401, 403)


@pytest.mark.parametrize("role", ["cashier", "kitchen", "storekeeper", "delivery"])
def test_non_managers_cannot_use_shift_admin_routes(client, db_session, linked, menu, role):  # noqa: F811
    u = _u(db_session, linked, role, f"{role}@t.local")
    h = _hdr(u)
    for method, path in NEW_ROUTES:
        kw = {"json": {"user_id": str(uuid.uuid4())}} if method == "put" else {}
        assert getattr(client, method)(B + path, headers=h, **kw).status_code == 403, (role, path)


def test_other_business_cannot_touch_my_shift_or_order(client, db_session, linked, menu):  # noqa: F811
    mine = _u(db_session, linked, "cashier", "c@t.local")
    s = Shift(business_id=mine.business_id, user_id=mine.id, started_at=__import__("datetime").datetime(2026, 1, 1))
    db_session.add(s)
    db_session.commit()
    _order(db_session, menu)
    oid = db_session.scalar(select(Order.id))
    foreign_mgr = _u(db_session, linked, "manager", "fm@t.local", "b")
    h = _hdr(foreign_mgr)
    assert client.post(f"{B}/shifts/{s.id}/end", headers=h).status_code == 404
    assert client.put(f"{B}/orders/{oid}/cashier", json={"user_id": str(mine.id)},
                      headers=h).status_code == 404
    assert client.delete(f"{B}/orders/{oid}/cashier", headers=h).status_code == 404
    assert client.get(f"{B}/shifts?day=all", headers=h).json() == []
    db_session.expire_all()
    assert db_session.get(Shift, s.id).ended_at is None


def test_cannot_assign_a_cashier_from_another_business(client, db_session, linked, menu):  # noqa: F811
    mgr = _u(db_session, linked, "manager", "m@t.local")
    foreign_cashier = _u(db_session, linked, "cashier", "fc@t.local", "b")
    _order(db_session, menu)
    oid = db_session.scalar(select(Order.id))
    r = client.put(f"{B}/orders/{oid}/cashier", json={"user_id": str(foreign_cashier.id)},
                   headers=_hdr(mgr))
    assert r.status_code == 404


def test_deactivated_cashier_cannot_be_assigned(client, db_session, linked, menu):  # noqa: F811
    mgr = _u(db_session, linked, "manager", "m@t.local")
    c = _u(db_session, linked, "cashier", "c@t.local")
    c.is_active = False
    db_session.commit()
    _order(db_session, menu)
    oid = db_session.scalar(select(Order.id))
    assert client.put(f"{B}/orders/{oid}/cashier", json={"user_id": str(c.id)},
                      headers=_hdr(mgr)).status_code == 404


@pytest.mark.parametrize("bad", [{}, {"user_id": "not-a-uuid"}, {"user_id": None}, []])
def test_override_rejects_malformed_bodies(client, db_session, linked, menu, bad):  # noqa: F811
    mgr = _u(db_session, linked, "manager", "m@t.local")
    _order(db_session, menu)
    oid = db_session.scalar(select(Order.id))
    assert client.put(f"{B}/orders/{oid}/cashier", json=bad, headers=_hdr(mgr)).status_code == 422


@pytest.mark.parametrize("path", ["/shifts?day=week", "/orders?day=%27%3B--", "/summary?day=x"])
def test_bad_day_parameter_is_a_422_not_a_500(client, db_session, linked, menu, path):  # noqa: F811
    mgr = _u(db_session, linked, "manager", "m@t.local")
    assert client.get(B + path, headers=_hdr(mgr)).status_code == 422


def test_inactive_user_cannot_log_in_or_open_a_shift(client, db_session, linked, menu):  # noqa: F811
    from sqlalchemy import select as sel
    from app.models import Business
    from tests.conftest import TEST_PASSWORD
    c = _u(db_session, linked, "cashier", "c@t.local")
    c.is_active = False
    db_session.commit()
    slug = db_session.scalar(sel(Business.slug).where(Business.id == c.business_id))
    r = client.post("/api/v1/auth/login", json={"business_slug": slug, "email": c.email,
                                                "password": TEST_PASSWORD})
    assert r.status_code == 401
    assert db_session.scalars(select(Shift)).all() == []


def test_logout_with_unknown_token_changes_nothing(client, db_session, linked, menu):  # noqa: F811
    c = _u(db_session, linked, "cashier", "c@t.local")
    s = Shift(business_id=c.business_id, user_id=c.id, started_at=__import__("datetime").datetime(2026, 1, 1))
    db_session.add(s)
    db_session.commit()
    assert client.post("/api/v1/auth/logout", json={"refresh_token": "x" * 43}).status_code == 204
    db_session.expire_all()
    assert db_session.get(Shift, s.id).ended_at is None


def test_kitchen_orders_have_no_cashier_or_money(client, db_session, linked, menu):  # noqa: F811
    k = _u(db_session, linked, "kitchen", "k@t.local")
    c = _u(db_session, linked, "cashier", "c@t.local")
    _order(db_session, menu)
    o = db_session.scalar(select(Order))
    db_session.add(Shift(business_id=c.business_id, user_id=c.id,
                         started_at=o.created_at.replace(year=2000)))
    db_session.commit()
    got = client.get(f"{B}/orders", headers=_hdr(k)).json()[0]
    assert got["total"] is None and got["customer_phone"] is None
    assert got["cashier_name"] is None and got["cashier_id"] is None
    assert client.get(f"{B}/summary", headers=_hdr(k)).status_code == 403
