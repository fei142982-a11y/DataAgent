from __future__ import annotations

from app.agent.chart_recommender import infer_column_schemas, recommend_chart


def test_time_series_dual_axis_line_chart() -> None:
    cols = ["month", "net_gmv", "mom_growth_pct"]
    rows = [
        {"month": "2025-10", "net_gmv": 420000.0, "mom_growth_pct": 5.2},
        {"month": "2025-11", "net_gmv": 690000.0, "mom_growth_pct": 64.3},
        {"month": "2025-12", "net_gmv": 480000.0, "mom_growth_pct": -30.4},
    ]
    schemas = infer_column_schemas(cols, rows)
    assert schemas[0].data_type == "date"
    assert schemas[1].data_type == "number"

    rec = recommend_chart("统计每月净营收和环比增长率趋势", schemas, rows)
    assert rec.chart_type == "line"
    assert len(rec.echarts_option["yAxis"]) == 2  # 自动双 Y 轴


def test_payment_share_pie_chart() -> None:
    cols = ["payment_method", "gmv"]
    rows = [
        {"payment_method": "微信支付", "gmv": 120000.0},
        {"payment_method": "支付宝", "gmv": 98000.0},
        {"payment_method": "花呗", "gmv": 32000.0},
    ]
    schemas = infer_column_schemas(cols, rows)
    rec = recommend_chart("统计不同支付方式的成交金额占比", schemas, rows, chart_hint="pie")
    assert rec.chart_type == "pie"
    assert rec.echarts_option["series"][0]["type"] == "pie"


def test_single_row_kpi_card() -> None:
    cols = ["total_gmv", "valid_orders"]
    rows = [{"total_gmv": 5200000.5, "valid_orders": 6500}]
    schemas = infer_column_schemas(cols, rows)
    rec = recommend_chart("统计全年总成交额与有效订单数", schemas, rows)
    assert rec.chart_type == "kpi"
