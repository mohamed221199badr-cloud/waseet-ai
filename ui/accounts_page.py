"""Accounts (الحسابات): confirmed-order totals for a day. Read-only."""

import streamlit as st

from ui import api_client, charts
from ui.common import DAY_AR, client, day_picker, money, show_error


REFRESH_SECONDS = 30


def accounts_page() -> None:
    st.title("الحسابات")
    _live_accounts()


@st.fragment(run_every=REFRESH_SECONDS)
def _live_accounts() -> None:
    """Re-reads the summary every REFRESH_SECONDS so the numbers and charts follow new orders
    without a manual reload (same pattern as the Orders page)."""
    day = day_picker("acc-day")
    s = client().board_summary(day)
    st.subheader(f"ملخص {DAY_AR[day]} (الطلبات المتأكدة بس)")
    a, b, c = st.columns(3)
    a.metric("عدد الطلبات", s["orders"])
    b.metric("إجمالي المبيعات (ج)", money(s["revenue"]))
    c.metric("متوسط الطلب (ج)", money(s["average"]))
    if s["pending"]:
        st.warning(f"في {s['pending']} طلب مستني الكاشير ومش محسوب.")
    _hours_section(s)
    _methods_section(s)
    _items_section(s)
    _staff_section(s, day)


LTR_CSS = ("<style>[data-testid='stVegaLiteChart'] {direction: ltr;}</style>")


def _hours_section(s) -> None:
    """Sales by hour: the chart with its hourly table beside it."""
    # the page is right-to-left; Vega-Lite lays out its axes and legend left-to-right
    st.markdown(LTR_CSS, unsafe_allow_html=True)
    st.subheader("المبيعات على مدار اليوم (ساعات الذروة بالأحمر)")
    by_hour = s.get("by_hour") or []
    if not by_hour:
        st.info("مفيش مبيعات في الفترة دي.")
        return
    chart, table = st.columns([3, 2])
    with chart:
        st.altair_chart(charts.hour_chart(by_hour), use_container_width=True, theme=None)
    with table:
        st.table([{"الساعة": f"{h['hour']:02d}:00", "الطلبات": h["orders"],
                   "المبيعات (ج)": money(h["revenue"])} for h in by_hour])


def _methods_section(s) -> None:
    """Pickup vs delivery: the chart with its table beside it."""
    st.subheader("استلام مقابل دليفري")
    chart, table = st.columns([3, 2])
    with chart:
        if s["orders"]:
            st.altair_chart(charts.method_chart(s["by_method"]), use_container_width=True,
                            theme=None)
    with table:
        st.table([{"النوع": "استلام من المحل", "الطلبات": s["by_method"]["pickup"]["orders"],
                   "الإجمالي (ج)": money(s["by_method"]["pickup"]["total"])},
                  {"النوع": "دليفري", "الطلبات": s["by_method"]["delivery"]["orders"],
                   "الإجمالي (ج)": money(s["by_method"]["delivery"]["total"])}])


def _items_section(s) -> None:
    """Top items: the chart with its table beside it."""
    st.subheader("أكتر الأصناف مبيعاً")
    if not s["top_items"]:
        st.info("مفيش مبيعات في الفترة دي.")
        return
    chart, table = st.columns([3, 2])
    with chart:
        st.altair_chart(charts.items_chart(s["top_items"]), use_container_width=True,
                        theme=None)
    with table:
        st.table([{"الصنف": r["item"], "الكمية": r["qty"], "الإجمالي (ج)": money(r["total"])}
                  for r in s["top_items"]])


MANAGER_ROLES = ("owner", "manager")


def _staff_section(s, day: str) -> None:
    """Who was on shift for each order. A cashier's shift runs from their login to their
    logout; the manager can close a forgotten shift here."""
    st.subheader("العمال اللي استلموا الطلبات")
    rows = [{"الكاشير": r["name"], "الطلبات": r["orders"], "الإجمالي (ج)": money(r["total"])}
            for r in s.get("by_cashier", [])]
    ns = s.get("no_shift") or {"orders": 0, "total": "0"}
    if ns["orders"]:
        rows.append({"الكاشير": "بدون وردية", "الطلبات": ns["orders"],
                     "الإجمالي (ج)": money(ns["total"])})
    if rows:
        st.table(rows)
    else:
        st.info("مفيش طلبات متأكدة في الفترة دي.")
    shifts = client().board_shifts(day)
    if not shifts:
        return
    st.markdown("**الورديات**")
    is_manager = st.session_state.get("me", {}).get("role") in MANAGER_ROLES
    for sh in shifts:
        c1, c2 = st.columns([4, 1])
        end = f"لحد {sh['ended_at'][11:]}" if sh["ended_at"] else "شغّالة دلوقتي 🟢"
        c1.write(f"{sh['cashier_name']}: من {sh['started_at'][11:]} {end}")
        if sh["open"] and is_manager:
            if c2.button("إنهاء الوردية", key=f"end-{sh['id']}"):
                try:
                    client().end_shift(sh["id"])
                    st.rerun(scope="fragment")
                except api_client.ApiError as exc:
                    show_error(exc)
