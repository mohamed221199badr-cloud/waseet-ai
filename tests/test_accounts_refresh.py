"""The Accounts page refreshes itself: its body is a timed fragment that re-reads the
summary, so new confirmed orders show up in the numbers and charts."""

from streamlit.testing.v1 import AppTest

from ui import accounts_page

SCRIPT = """
import sys
sys.path.insert(0, ".")
import streamlit as st
from ui import accounts_page

calls = st.session_state.setdefault("calls", [])

class Fake:
    def board_summary(self, day):
        calls.append(day)
        n = len(calls)
        return {"orders": n, "pending": 0, "revenue": str(100 * n), "average": "100",
                "by_method": {"pickup": {"orders": n, "total": str(100 * n)},
                              "delivery": {"orders": 0, "total": "0"}},
                "top_items": [{"item": "x", "qty": "1", "total": "100"}],
                "by_hour": [{"hour": 12, "orders": n, "revenue": str(100 * n)}],
                "by_cashier": [], "no_shift": {"orders": 0, "total": "0"}}

    def board_shifts(self, day):
        return []

st.session_state.api = Fake()   # ui.common.client() returns this; no module is patched
accounts_page.accounts_page()
"""


def test_refresh_interval_is_30_seconds():
    assert accounts_page.REFRESH_SECONDS == 30


def test_page_renders_and_rereads_the_summary_on_rerun():
    at = AppTest.from_string(SCRIPT).run()
    assert not at.exception
    first = [m.value for m in at.metric][0]
    at.run()  # what the timed fragment triggers every 30 s
    assert not at.exception
    assert [m.value for m in at.metric][0] != first   # a new API read, new numbers
    assert len(at.session_state["calls"]) >= 2
