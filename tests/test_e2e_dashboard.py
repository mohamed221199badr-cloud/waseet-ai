"""End to end, all local: a simulated Telegram order (same entry point the bot uses) goes
through the real API and database, and the real Streamlit pages read it back through the
real API client. Logins, shifts and every dashboard button are exercised per role.
Nothing here talks to Telegram, Google or any deployed service."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from app.main import app
from app.models import Business, User
from app.models_orders import Order
from app.models_shifts import Shift
from tests.conftest import TEST_PASSWORD
from tests.conftest import test_password_hash as _pw_hash
from tests.test_board import _order
from tests.test_intake import shop  # noqa: F401
from tests.test_menu_buttons_v18 import linked, menu  # noqa: F401

BASE = "http://testserver"
APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")


def _user(db, linked, role, name, email):  # noqa: F811
    u = User(business_id=linked["ids"]["a"], full_name=name, email=email, role=role,
             password_hash=_pw_hash())
    db.add(u)
    db.commit()
    return u


@pytest.fixture()
def people(db_session, linked):  # noqa: F811
    return {
        "cashier": _user(db_session, linked, "cashier", "أحمد سمير", "ahmed@beit-lahma.example"),
        "cashier2": _user(db_session, linked, "cashier", "منى حسن", "mona@beit-lahma.example"),
        "manager": _user(db_session, linked, "manager", "هدى إبراهيم", "huda@beit-lahma.example"),
        "kitchen": _user(db_session, linked, "kitchen", "خالد عادل", "khaled@beit-lahma.example"),
    }


def _slug(db, linked):  # noqa: F811
    return db.scalar(select(Business.slug).where(Business.id == linked["ids"]["a"]))


class Dash:
    """The real dashboard script, bound to the real API through an in-process client."""

    def __init__(self, db, linked, user):  # noqa: F811
        from ui import api_client

        self.http = TestClient(app, base_url=BASE)
        self.at = AppTest.from_file(APP, default_timeout=30)
        self.at.session_state["api"] = api_client.ApiClient(BASE + "/api/v1", http=self.http)
        self.at.run()
        ti = {t.label: t for t in self.at.text_input}
        ti["معرّف الشركة (slug)"].set_value(_slug(db, linked))
        ti["الإيميل"].set_value(user.email)
        ti["كلمة السر"].set_value(TEST_PASSWORD)
        self.at.button[0].click().run()
        assert not self.at.exception, self.at.exception

    def page(self, name):
        self.at.sidebar.radio[0].set_value(name).run()
        assert not self.at.exception, (name, self.at.exception)
        return self.at

    def text(self):
        parts = [m.value for m in self.at.markdown] + [m.value for m in self.at.caption]
        parts += [e.label for e in self.at.expander]
        parts += [str(t.value) for t in self.at.table]
        parts += [m.value for m in self.at.metric] + [s.value for s in self.at.subheader]
        parts += [s.value for s in self.at.success] + [s.value for s in self.at.info]
        parts += [s.value for s in self.at.warning] + [s.value for s in self.at.error]
        return "\n".join(str(p) for p in parts)


def test_login_per_role_shows_the_right_pages(db_session, linked, menu, people):  # noqa: F811
    expect = {"cashier": ["الطلبات", "العملاء"], "kitchen": ["المطبخ"],
              "manager": ["الطلبات", "المطبخ", "الحسابات", "المنيو", "العملاء", "البوت", "الموظفون"]}
    for role, pages in expect.items():
        d = Dash(db_session, linked, people[role])
        assert list(d.at.sidebar.radio[0].options) == pages, role


def test_wrong_password_is_refused(db_session, linked, menu, people):  # noqa: F811
    d = Dash.__new__(Dash)
    from ui import api_client
    d.http = TestClient(app, base_url=BASE)
    d.at = AppTest.from_file(APP, default_timeout=30)
    d.at.session_state["api"] = api_client.ApiClient(BASE + "/api/v1", http=d.http)
    d.at.run()
    ti = {t.label: t for t in d.at.text_input}
    ti["معرّف الشركة (slug)"].set_value(_slug(db_session, linked))
    ti["الإيميل"].set_value(people["cashier"].email)
    ti["كلمة السر"].set_value("wrong-password")
    d.at.button[0].click().run()
    assert any("غير صحيحة" in e.value for e in d.at.error)
    assert db_session.scalars(select(Shift)).all() == []


def test_bot_order_flows_to_every_page_with_the_shift_cashier(db_session, linked, menu, people):  # noqa: F811
    cashier = Dash(db_session, linked, people["cashier"])          # shift opens at login
    assert db_session.scalar(select(Shift).where(Shift.user_id == people["cashier"].id))
    _order(db_session, menu)                                       # simulated Telegram order
    order = db_session.scalar(select(Order))
    assert order.status == "confirmed"

    t = cashier.page("الطلبات") and cashier.text()
    assert "أحمد سمير" in t and f"#{str(order.id)[:8]}" in t       # cashier line + order
    assert "الكاشير: أحمد سمير" in t

    kitchen = Dash(db_session, linked, people["kitchen"])
    k = kitchen.page("المطبخ") and kitchen.text()
    assert f"#{str(order.id)[:8]}" in k
    assert "جنيه" not in k and "01" not in k.replace(str(order.id), "")   # no money, no phone

    mgr = Dash(db_session, linked, people["manager"])
    a = mgr.page("الحسابات") and mgr.text()
    assert "العمال اللي استلموا الطلبات" in a and "أحمد سمير" in a
    assert "بدون وردية" not in a.split("العمال اللي استلموا الطلبات")[1].split("الوردية")[0] \
        or "بدون وردية" not in a
    assert mgr.page("العملاء") is not None and mgr.page("الموظفون") is not None
    assert mgr.page("البوت") is not None


def test_logout_button_ends_the_shift_on_the_server(db_session, linked, menu, people):  # noqa: F811
    d = Dash(db_session, linked, people["cashier"])
    d.at.sidebar.button[0].click().run()
    assert "me" not in d.at.session_state
    db_session.expire_all()
    s = db_session.scalar(select(Shift).where(Shift.user_id == people["cashier"].id))
    assert s.end_reason == "logout"
    _order(db_session, menu)
    mgr = Dash(db_session, linked, people["manager"])
    assert "بدون وردية" in (mgr.page("الحسابات") and mgr.text())


def test_manager_buttons_end_shift_and_change_cashier(db_session, linked, menu, people):  # noqa: F811
    Dash(db_session, linked, people["cashier"])
    _order(db_session, menu)
    mgr = Dash(db_session, linked, people["manager"])
    mgr.page("الحسابات")
    end = [b for b in mgr.at.button if b.label == "إنهاء الوردية"]
    assert len(end) == 1
    end[0].click().run()
    assert not mgr.at.exception
    db_session.expire_all()
    assert db_session.scalar(select(Shift).where(Shift.user_id == people["cashier"].id)
                             ).end_reason == "manager"
    # change cashier on the order
    mgr.page("الطلبات")
    sel = [s for s in mgr.at.selectbox if s.label == "الكاشير"]
    assert sel, "change-cashier picker missing"
    sel[0].set_value("منى حسن").run()
    save = [b for b in mgr.at.button if b.key and b.key.startswith("cs-save-")]
    save[0].click().run()
    assert "الكاشير: منى حسن (اتعدّل من المدير)" in mgr.text()
    # and clear it again
    clr = [b for b in mgr.at.button if b.key and b.key.startswith("cs-clr-")]
    assert clr
    clr[0].click().run()
    assert "منى حسن" not in mgr.text().split("الكاشير:")[1][:30]


def test_cashier_has_no_manager_controls(db_session, linked, menu, people):  # noqa: F811
    d = Dash(db_session, linked, people["cashier"])
    _order(db_session, menu)
    d.page("الطلبات")
    assert not [b for b in d.at.button if b.key and b.key.startswith("cs-")]
    r = d.http.put(f"/api/v1/board/orders/x/cashier", json={"user_id": "x"},
                   headers={"Authorization": f"Bearer {d.at.session_state['api'].token}"})
    assert r.status_code in (403, 422)


def test_sheet_row_is_produced_for_a_bot_order(db_session, linked, menu, people, monkeypatch):  # noqa: F811
    """The row the bot sends to the Google Sheet is built when the order is confirmed. Only
    the row is checked here; the HTTP post to Google is never made."""
    from app.chat import callbacks as cb_codec
    from app.notify import sheet_log
    from app.telegram import service as svc
    from tests.test_checkout import _fill_cart
    from tests.test_menu_buttons_v18 import CHAT, _cb, tap

    monkeypatch.setattr(sheet_log, "enabled", lambda: True)
    _fill_cart(db_session, menu)
    tap(db_session, cb_codec.build("ckgo"))
    tap(db_session, cb_codec.build("ckdel", "pickup"))
    replies = svc.handle_update(db_session, _cb(CHAT, cb_codec.build("ckok")))
    rows = [r.sheet_row for r in replies if r.sheet_row]
    assert len(rows) == 1 and rows[0]
    assert rows[0]["order_id"] == str(db_session.scalar(select(Order.id)))[:8]
    assert rows[0]["total"] == "450.00"
    assert "cashier" in rows[0]
