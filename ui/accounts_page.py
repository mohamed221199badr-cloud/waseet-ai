"""Accounts (الحسابات): confirmed-order totals for a day. Read-only."""

import streamlit as st

from ui import charts
from ui.common import DAY_AR, client, day_picker, money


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
    if s["orders"]:
        _charts(s)
    st.subheader("استلام ودليفري")
    st.table([{"النوع": "استلام من المحل", "الطلبات": s["by_method"]["pickup"]["orders"],
               "الإجمالي (ج)": money(s["by_method"]["pickup"]["total"])},
              {"النوع": "دليفري", "الطلبات": s["by_method"]["delivery"]["orders"],
               "الإجمالي (ج)": money(s["by_method"]["delivery"]["total"])}])
    st.subheader("أكتر الأصناف مبيعاً")
    if s["top_items"]:
        st.table([{"الصنف": r["item"], "الكمية": r["qty"], "الإجمالي (ج)": money(r["total"])}
                  for r in s["top_items"]])
    else:
        st.info("مفيش مبيعات في الفترة دي.")


def _charts(s) -> None:
    """Three charts from the summary numbers: peak hours, top items, pickup vs delivery."""
    # the page is right-to-left; Vega-Lite lays out its axes and legend left-to-right
    st.markdown("<style>[data-testid='stVegaLiteChart'] {direction: ltr;}</style>",
                unsafe_allow_html=True)
    by_hour = s.get("by_hour") or []
    if by_hour:
        st.subheader("المبيعات على مدار اليوم (ساعات الذروة بالأحمر)")
        st.altair_chart(charts.hour_chart(by_hour), use_container_width=True, theme=None)
    left, right = st.columns(2)
    with left:
        st.subheader("أعلى الأصناف مبيعاً")
        if s["top_items"]:
            st.altair_chart(charts.items_chart(s["top_items"]), use_container_width=True,
                            theme=None)
    with right:
        st.subheader("استلام مقابل دليفري")
        st.altair_chart(charts.method_chart(s["by_method"]), use_container_width=True,
                        theme=None)
