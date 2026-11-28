"""Accounts-page chart data: peak hours, quiet-hour filling, item and method frames."""

from ui import charts

BY_HOUR = [{"hour": 12, "orders": 3, "revenue": "900"}, {"hour": 14, "orders": 1, "revenue": "200"},
           {"hour": 19, "orders": 4, "revenue": "1500"}]


def test_peak_hours_are_the_top_revenue_hours_in_clock_order():
    assert charts.peak_hours(BY_HOUR) == [12, 19]
    assert charts.peak_hours([]) == []


def test_hour_frame_fills_quiet_hours_and_marks_peaks():
    df = charts.hour_frame(BY_HOUR)
    assert list(df["الساعة"]) == [f"{h:02d}:00" for h in range(12, 20)]
    assert df.loc[df["الساعة"] == "13:00", "المبيعات"].item() == 0
    assert df.loc[df["الساعة"] == "19:00", "الذروة"].item() == "ساعات الذروة"
    assert df.loc[df["الساعة"] == "14:00", "الذروة"].item() == "باقي الساعات"


def test_empty_data_gives_empty_frames_and_charts_still_build():
    assert charts.hour_frame([]).empty and charts.items_frame([]).empty
    charts.hour_chart([]).to_dict()


def test_items_frame_keeps_top_six_and_money_as_numbers():
    items = [{"item": f"i{n}", "qty": "1", "total": str(100 - n)} for n in range(9)]
    df = charts.items_frame(items)
    assert len(df) == 6 and df["المبيعات"].iloc[0] == 100.0


def test_method_chart_uses_both_methods_and_cairo_font():
    bm = {"pickup": {"orders": 2, "total": "300"}, "delivery": {"orders": 5, "total": "900"}}
    assert list(charts.method_frame(bm)["الإجمالي"]) == [300.0, 900.0]
    spec = charts.method_chart(bm).to_dict()
    assert spec["config"]["font"] == "Cairo"
