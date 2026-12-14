"""
结果集 Schema 推断 + ECharts 动态图表推荐与配置构建器。
特点：
  1. 自动识别每列真实类型（date / number / string / boolean）。
  2. 结合问题语义、LLM chart_hint 与数据结构决定最优图表（line / bar / pie / kpi / table）。
  3. 当折线/柱状图同时包含「绝对额」与「百分比/比率」列时，自动拆分双 Y 轴，避免小量纲指标被压扁。
"""

from __future__ import annotations

import re
from typing import Any

from app.models import ChartRecommendation, ChartSeries, ColumnSchema

PALETTE = ["#1D4ED8", "#0F766E", "#D97706", "#7C3AED", "#DC2626", "#0284C7"]
DATE_LIKE_COL = re.compile(r"(?:^|_)(month|date|day|week|year|quarter|period|time|dt|ym)(?:$|_)", re.IGNORECASE)
DATE_VALUE_PAT = re.compile(r"^\d{4}[-/]\d{2}(?:[-/]\d{2})?(?:\s+\d{2}:\d{2}(?::\d{2})?)?$")
PCT_LIKE_COL = re.compile(r"(pct|rate|ratio|share|growth|margin|percent|占比|率)", re.IGNORECASE)
PIE_QUESTION_PAT = re.compile(r"(占比|比例|构成|分布|份额|饼图)")
LINE_QUESTION_PAT = re.compile(r"(趋势|走势|每月|按月|月度|按天|每日|环比|同比|变化|曲线)")


def infer_column_schemas(columns: list[str], rows: list[dict[str, Any]]) -> list[ColumnSchema]:
    schemas: list[ColumnSchema] = []
    sample_rows = rows[:40]
    for col in columns:
        values = [r.get(col) for r in sample_rows if r.get(col) is not None]
        if not values:
            schemas.append(ColumnSchema(name=col, data_type="unknown"))
            continue

        if all(isinstance(v, bool) for v in values):
            dtype = "boolean"
        elif all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            dtype = "number"
        elif all(isinstance(v, str) and bool(DATE_VALUE_PAT.match(v.strip())) for v in values):
            dtype = "date"
        elif DATE_LIKE_COL.search(col) and all(isinstance(v, str) and len(v) <= 20 for v in values):
            dtype = "date"
        else:
            dtype = "string"

        schemas.append(ColumnSchema(name=col, data_type=dtype))
    return schemas


def _build_line_or_bar_option(
    chart_type: str,
    title: str,
    x_field: str,
    y_fields: list[str],
    rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[ChartSeries]]:
    x_data = [str(r.get(x_field, "")) for r in rows]
    # 判断是否需要双 Y 轴：优先拆出百分比/率列；若无百分比列但数值列跨度 >20 倍也自动拆双轴；
    # 若已有百分比列占右轴，则剔除与主轴量纲相差 >20 倍的小量纲辅助列（仍完整保留在下方数据表），防止折线被压平贴地。
    pct_fields = [f for f in y_fields if PCT_LIKE_COL.search(f)]
    normal_fields = [f for f in y_fields if f not in pct_fields]

    def _max_abs(field: str) -> float:
        vals = [abs(float(r[field])) for r in rows if isinstance(r.get(field), (int, float))]
        return max(vals) if vals else 0.0

    right_fields: list[str] = []
    left_fields: list[str] = []
    if pct_fields and normal_fields:
        normal_sorted = sorted(normal_fields, key=_max_abs, reverse=True)
        top_scale = _max_abs(normal_sorted[0])
        left_fields = [
            f for f in normal_sorted
            if top_scale == 0 or _max_abs(f) >= top_scale / 20.0
        ][:2]
        right_fields = pct_fields[:2]
    elif len(normal_fields) >= 2:
        normal_sorted = sorted(normal_fields, key=_max_abs, reverse=True)
        top_scale = _max_abs(normal_sorted[0])
        left_fields = [normal_sorted[0]]
        for f in normal_sorted[1:3]:
            if top_scale > 0 and _max_abs(f) < top_scale / 20.0:
                right_fields.append(f)
            else:
                left_fields.append(f)
    else:
        left_fields = (normal_fields or pct_fields)[:3]

    active_fields = left_fields + right_fields
    use_dual_axis = bool(left_fields and right_fields)
    right_is_pct = bool(right_fields and all(f in pct_fields for f in right_fields))

    y_axis: list[dict[str, Any]] = [
        {
            "type": "value",
            "name": left_fields[0] if left_fields else y_fields[0],
            "splitLine": {"lineStyle": {"color": "#E2E8F0", "type": "dashed"}},
            "axisLabel": {"color": "#475569", "fontSize": 11},
        }
    ]
    if use_dual_axis:
        y_axis.append(
            {
                "type": "value",
                "name": right_fields[0],
                "splitLine": {"show": False},
                "axisLabel": {
                    "color": "#475569",
                    "fontSize": 11,
                    "formatter": "{value}%" if right_is_pct else "{value}",
                },
            }
        )

    series_list: list[dict[str, Any]] = []
    series_meta: list[ChartSeries] = []
    for idx, field in enumerate(active_fields[:4]):
        on_right = field in right_fields
        s_type = "line" if (chart_type == "line" or (use_dual_axis and on_right)) else "bar"
        color = PALETTE[idx % len(PALETTE)]
        item: dict[str, Any] = {
            "name": field,
            "type": s_type,
            "yAxisIndex": 1 if (use_dual_axis and on_right) else 0,
            "data": [r.get(field) for r in rows],
            "itemStyle": {"color": color},
        }
        if s_type == "line":
            item["smooth"] = True
            item["symbolSize"] = 6
            item["lineStyle"] = {"width": 2.5, "color": color}
            if len(active_fields) == 1:
                item["areaStyle"] = {"color": "rgba(29, 78, 216, 0.10)"}
        else:
            item["barMaxWidth"] = 36
            item["itemStyle"] = {"color": color, "borderRadius": [4, 4, 0, 0]}

        series_list.append(item)
        series_meta.append(ChartSeries(name=field, field=field, type=s_type))

    rotate = 28 if len(x_data) > 7 or any(len(x) > 8 for x in x_data) else 0
    option: dict[str, Any] = {
        "color": PALETTE,
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow" if chart_type == "bar" else "line"}},
        "legend": {"top": 4, "textStyle": {"color": "#334155", "fontSize": 12}},
        "grid": {"left": 56, "right": 56 if use_dual_axis else 24, "top": 44, "bottom": 52 if rotate else 36},
        "xAxis": {
            "type": "category",
            "data": x_data,
            "axisLine": {"lineStyle": {"color": "#CBD5E1"}},
            "axisLabel": {"color": "#475569", "fontSize": 11, "rotate": rotate},
        },
        "yAxis": y_axis,
        "series": series_list,
    }
    return option, series_meta


def _build_pie_option(
    title: str,
    x_field: str,
    y_field: str,
    rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[ChartSeries]]:
    data = [
        {"name": str(r.get(x_field, "未知")), "value": r.get(y_field, 0)}
        for r in rows[:10]
    ]
    option = {
        "color": PALETTE,
        "tooltip": {"trigger": "item", "formatter": "{b}: {c} ({d}%)"},
        "legend": {"bottom": 4, "textStyle": {"color": "#334155", "fontSize": 12}},
        "series": [
            {
                "name": y_field,
                "type": "pie",
                "radius": ["40%", "68%"],
                "center": ["50%", "46%"],
                "itemStyle": {"borderRadius": 5, "borderColor": "#FFFFFF", "borderWidth": 2},
                "label": {"formatter": "{b}\n{d}%", "fontSize": 11, "color": "#334155"},
                "data": data,
            }
        ],
    }
    return option, [ChartSeries(name=y_field, field=y_field, type="pie")]


def recommend_chart(
    question: str,
    columns: list[ColumnSchema],
    rows: list[dict[str, Any]],
    chart_hint: str | None = None,
    title_hint: str | None = None,
) -> ChartRecommendation:
    title = (title_hint or question[:28]).strip()
    if not rows or not columns:
        return ChartRecommendation(
            chart_type="table",
            title=title,
            reason="查询结果为空，默认展示数据表视图。",
        )

    date_cols = [c.name for c in columns if c.data_type == "date"]
    num_cols = [c.name for c in columns if c.data_type == "number"]
    dim_cols = [c.name for c in columns if c.data_type in ("string", "boolean")]

    # 单行汇总结果 -> KPI 卡片视图
    if len(rows) == 1 and num_cols:
        return ChartRecommendation(
            chart_type="kpi",
            title=title,
            y_fields=num_cols[:6],
            reason="返回单行汇总指标，适合以 KPI 指标卡与明细表展示。",
        )

    # 无数值列或行数过多不适合直接画分类图 -> 透视/明细表
    if not num_cols or (not date_cols and not dim_cols):
        return ChartRecommendation(
            chart_type="table",
            title=title,
            reason="结果以明细文本维度为主，默认推荐数据表格展示。",
        )

    # 选定维度轴与指标列（排除明显是排名序号 rn 的列作为主指标）
    metric_cols = [c for c in num_cols if c.lower() not in ("rn", "rank", "id", "user_id", "order_id", "product_id")]
    if not metric_cols:
        metric_cols = num_cols

    x_field = date_cols[0] if date_cols else dim_cols[0]
    hint = (chart_hint or "").lower().strip()

    # 检查是否满足饼图条件（2~8 项、无时间维度、全非负）
    can_pie = (
        not date_cols
        and 2 <= len(rows) <= 8
        and len(dim_cols) == 1
        and all((r.get(metric_cols[0]) or 0) >= 0 for r in rows)
    )

    if len(rows) > 36 and not date_cols:
        return ChartRecommendation(
            chart_type="table",
            title=title,
            x_field=x_field,
            y_fields=metric_cols[:3],
            reason=f"返回 {len(rows)} 条明细分类记录，优先采用表格展示并支持导出 CSV。",
        )

    # 决策优先级：时间序列 -> 折线图；占比类 -> 饼图；其余分类对比 -> 柱状图
    if date_cols or (hint == "line" and len(rows) >= 3) or (LINE_QUESTION_PAT.search(question) and len(rows) >= 3):
        chosen_y = metric_cols[:3]
        option, series = _build_line_or_bar_option("line", title, x_field, chosen_y, rows)
        return ChartRecommendation(
            chart_type="line",
            title=title,
            x_field=x_field,
            y_fields=chosen_y,
            series=series,
            reason="检测到时间序列/趋势维度，自动采用折线图（含多量纲双 Y 轴自适应）。",
            echarts_option=option,
        )

    if can_pie and (hint == "pie" or PIE_QUESTION_PAT.search(question)):
        # 饼图优先展示绝对值或占比主指标
        primary_metric = next((c for c in metric_cols if not PCT_LIKE_COL.search(c)), metric_cols[0])
        option, series = _build_pie_option(title, x_field, primary_metric, rows)
        return ChartRecommendation(
            chart_type="pie",
            title=title,
            x_field=x_field,
            y_fields=[primary_metric],
            series=series,
            reason="检测到单一维度占比分布（<=8 类），自动推荐环形饼图。",
            echarts_option=option,
        )

    if hint == "table" and len(dim_cols) >= 3:
        return ChartRecommendation(
            chart_type="table",
            title=title,
            x_field=x_field,
            y_fields=metric_cols[:3],
            reason="多维度交叉明细，优先以数据表展示。",
        )

    # 默认分类对比 -> 柱状图（若多维拼接标签）
    plot_rows = rows[:20]
    plot_x = x_field
    if len(dim_cols) >= 2 and not date_cols:
        # 多维度且未聚合时组合前两个维度作为类目轴标签，避免 X 轴重复覆盖
        unique_first = {r.get(dim_cols[0]) for r in plot_rows}
        if len(unique_first) < len(plot_rows):
            plot_x = "__label__"
            plot_rows = [
                {**r, "__label__": f"{r.get(dim_cols[0], '')}·{r.get(dim_cols[1], '')}"}
                for r in plot_rows
            ]

    chosen_y = metric_cols[:3]
    option, series = _build_line_or_bar_option("bar", title, plot_x, chosen_y, plot_rows)
    return ChartRecommendation(
        chart_type="bar",
        title=title,
        x_field=x_field,
        y_fields=chosen_y,
        series=series,
        reason="检测到分类维度数值对比，自动推荐柱状图展示。",
        echarts_option=option,
    )
