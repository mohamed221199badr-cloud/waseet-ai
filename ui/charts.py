"""Accounts-page charts, built only from the /board/summary numbers (no extra API call).
Three charts: sales by hour (peak hours highlighted), top items, pickup vs delivery."""

import altair as alt
import pandas as pd

FONT = "Cairo"
GREEN, LIGHT, RED, GREY = "#1B7F5C", "#BFE3D3", "#D1495B", "#8A94A6"


def _style(chart: alt.Chart, height: int) -> alt.Chart:
    return (chart.properties(height=height)
            .configure(font=FONT, background="transparent")
            .configure_axis(labelFont=FONT, titleFont=FONT, labelFontSize=13, titleFontSize=13,
                            grid=False, domain=False, tickSize=0)
            .configure_legend(labelFont=FONT, titleFont=FONT, labelFontSize=13, orient="bottom",
                              direction="horizontal", symbolType="circle")
            .configure_view(stroke=None))


def hour_label(h: int) -> str:
    return f"{h:02d}:00"


def peak_hours(by_hour: list[dict], top: int = 2) -> list[int]:
    """The hours with the most revenue (ties: the earlier hour)."""
    ranked = sorted(by_hour, key=lambda r: (-float(r["revenue"]), r["hour"]))
    return sorted(r["hour"] for r in ranked[:top] if float(r["revenue"]) > 0)


def hour_frame(by_hour: list[dict]) -> pd.DataFrame:
    """Every hour between the first and last order (quiet hours show as 0)."""
    if not by_hour:
        return pd.DataFrame(columns=["الساعة", "المبيعات", "الطلبات", "الذروة"])
    got = {r["hour"]: r for r in by_hour}
    peaks = set(peak_hours(by_hour))
    rows = []
    for h in range(min(got), max(got) + 1):
        r = got.get(h)
        rows.append({"الساعة": hour_label(h), "المبيعات": float(r["revenue"]) if r else 0.0,
                     "الطلبات": r["orders"] if r else 0,
                     "الذروة": "ساعات الذروة" if h in peaks else "باقي الساعات"})
    return pd.DataFrame(rows)


def hour_chart(by_hour: list[dict]) -> alt.Chart:
    df = hour_frame(by_hour)
    c = alt.Chart(df).mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6).encode(
        x=alt.X("الساعة:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("المبيعات:Q", title=None, axis=alt.Axis(format=",.0f", tickCount=5)),
        color=alt.Color("الذروة:N", legend=None, scale=alt.Scale(
            domain=["ساعات الذروة", "باقي الساعات"], range=[RED, LIGHT])),
        tooltip=["الساعة", "المبيعات", "الطلبات"])
    return _style(c, 280)


def items_frame(top_items: list[dict], limit: int = 6) -> pd.DataFrame:
    return pd.DataFrame([{"الصنف": r["item"], "المبيعات": float(r["total"])}
                         for r in top_items[:limit]], columns=["الصنف", "المبيعات"])


def items_chart(top_items: list[dict]) -> alt.Chart:
    df = items_frame(top_items)
    c = alt.Chart(df).mark_bar(cornerRadiusEnd=6, color=GREEN).encode(
        y=alt.Y("الصنف:N", sort="-x", title=None, axis=alt.Axis(labelLimit=220)),
        x=alt.X("المبيعات:Q", title="المبيعات (ج)"),
        tooltip=["الصنف", "المبيعات"])
    return _style(c, max(120, 44 * len(df)))


def method_frame(by_method: dict) -> pd.DataFrame:
    names = {"pickup": "استلام من المحل", "delivery": "دليفري"}
    return pd.DataFrame([{"النوع": names[k], "الإجمالي": float(by_method[k]["total"]),
                          "الطلبات": by_method[k]["orders"]} for k in ("pickup", "delivery")])


def method_chart(by_method: dict) -> alt.Chart:
    df = method_frame(by_method)
    c = alt.Chart(df).mark_arc(innerRadius=62, outerRadius=105).encode(
        theta=alt.Theta("الإجمالي:Q"),
        color=alt.Color("النوع:N", title=None,
                        scale=alt.Scale(domain=["استلام من المحل", "دليفري"],
                                        range=[GREEN, RED])),
        tooltip=["النوع", "الإجمالي", "الطلبات"])
    return _style(c, 260)


def cashier_frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{"الكاشير": r["name"], "المبيعات": float(r["total"]),
                          "الطلبات": r["orders"]} for r in rows])


def cashier_chart(rows: list[dict]) -> alt.Chart:
    df = cashier_frame(rows)
    c = alt.Chart(df).mark_bar(cornerRadiusEnd=6, color=GREEN).encode(
        y=alt.Y("الكاشير:N", sort="-x", title=None, axis=alt.Axis(labelLimit=220)),
        x=alt.X("المبيعات:Q", title="المبيعات (ج)"),
        tooltip=["الكاشير", "المبيعات", "الطلبات"])
    return _style(c, max(100, 44 * len(df)))
