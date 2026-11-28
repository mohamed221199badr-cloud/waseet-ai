"""Accounts page: 'العمال اللي استلموا الطلبات' section, shift list, manager end button;
the logout button ends the server session."""

from streamlit.testing.v1 import AppTest

SCRIPT = """
import sys
sys.path.insert(0, ".")
import streamlit as st
from ui import accounts_page

ended = st.session_state.setdefault("ended", [])

class Fake:
    def board_summary(self, day):
        return {"orders": 3, "pending": 0, "revenue": "900", "average": "300",
                "by_method": {"pickup": {"orders": 3, "total": "900"},
                              "delivery": {"orders": 0, "total": "0"}},
                "top_items": [], "by_hour": [],
                "by_cashier": [{"id": "1", "name": "أحمد سمير", "orders": 2, "total": "600"}],
                "no_shift": {"orders": 1, "total": "300"}}

    def board_shifts(self, day):
        return [{"id": "s1", "user_id": "1", "cashier_name": "أحمد سمير",
                 "started_at": "2026-11-28 09:00", "ended_at": None,
                 "end_reason": None, "open": True},
                {"id": "s0", "user_id": "2", "cashier_name": "منى حسن",
                 "started_at": "2026-11-28 01:00", "ended_at": "2026-11-28 08:30",
                 "end_reason": "logout", "open": False}]

    def end_shift(self, sid):
        ended.append(sid)

st.session_state.api = Fake()
st.session_state.me = {"role": ROLE}
accounts_page.accounts_page()
"""


def _run(role):
    return AppTest.from_string(SCRIPT.replace("ROLE", repr(role))).run()


def test_section_lists_cashiers_and_no_shift_row():
    at = _run("manager")
    assert not at.exception
    assert any(h.value == "العمال اللي استلموا الطلبات" for h in at.subheader)
    cells = " ".join(str(t.value) for t in at.table)
    assert "أحمد سمير" in cells and "بدون وردية" in cells


def test_manager_can_end_an_open_shift_only():
    at = _run("manager")
    buttons = [b for b in at.button if b.label == "إنهاء الوردية"]
    assert len(buttons) == 1           # the closed shift has no button
    buttons[0].click().run()
    assert at.session_state["ended"] == ["s1"]


def test_non_manager_sees_no_end_button():
    at = _run("cashier")
    assert not [b for b in at.button if b.label == "إنهاء الوردية"]


def test_client_logout_calls_the_server_and_clears_tokens():
    from ui import api_client

    calls = []

    class H:
        def request(self, method, url, **kw):
            calls.append((method, url, kw.get("json")))

            class R:
                status_code = 204

                def json(self):
                    return None

            return R()

    c = api_client.ApiClient("http://x", http=H())
    c.token, c.refresh_token = "a", "r"
    c.logout()
    assert calls == [("POST", "http://x/auth/logout", {"refresh_token": "r"})]
    assert c.token is None and c.refresh_token is None


def test_client_logout_without_server_still_signs_out():
    import httpx

    from ui import api_client

    class H:
        def request(self, *a, **k):
            raise httpx.ConnectError("down")

    c = api_client.ApiClient("http://x", http=H())
    c.token, c.refresh_token = "a", "r"
    c.logout()
    assert c.token is None
