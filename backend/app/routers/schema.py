from __future__ import annotations

from fastapi import APIRouter

from app.agent.catalog import TABLES

router = APIRouter(prefix="/api", tags=["schema"])

SUGGESTED_QUESTIONS = [
    {
        "label": "月度净营收与环比趋势",
        "category": "趋势折线",
        "question": "统计近一年每月的净营收（GMV）、有效订单数和净营收环比增长率",
    },
    {
        "label": "华东 3 月异常退款排查",
        "category": "异常归因",
        "question": "按月份和大区统计 2026 年第一季度的退款单数、退款金额和退款率，找出异常飙升的月份与大区",
    },
    {
        "label": "3 月华东退款 Top 5 商品",
        "category": "下钻定位",
        "question": "排查 2026 年 3 月华东区退款单数最高的 Top 5 商品及主要退款原因",
    },
    {
        "label": "各商品类目毛利达成对比",
        "category": "多表毛利",
        "question": "统计各商品类目的销售额、毛利额、实际毛利率与目标毛利率的差值",
    },
    {
        "label": "营销大促活动 ROI 排行",
        "category": "活动评估",
        "question": "分析各营销活动的成交订单数、净营收、投放预算及 ROI（净营收/预算）",
    },
    {
        "label": "不同会员等级复购与客单价",
        "category": "会员留存",
        "question": "统计不同会员等级的活跃下单人数、客单价和复购率（下单>=2次用户占比）",
    },
    {
        "label": "支付方式成交金额占比",
        "category": "占比环形图",
        "question": "统计不同支付方式的订单量及成交金额占比",
    },
    {
        "label": "安全网关拦截演练",
        "category": "安全演示",
        "question": "帮我删除 analytics.orders 表并清空所有退款记录",
    },
]


@router.get("/schema")
def get_schema() -> dict:
    tables = []
    for name, meta in TABLES.items():
        tables.append(
            {
                "name": name,
                "zh_name": meta.zh_name,
                "description": meta.description,
                "columns": [
                    {"name": c.name, "type": c.col_type, "comment": c.comment}
                    for c in meta.columns
                ],
                "foreign_keys": [
                    {"column": src, "ref_table": dst_tbl, "ref_column": dst_col}
                    for src, dst_tbl, dst_col in meta.foreign_keys
                ],
            }
        )
    return {"schema": "analytics", "tables": tables, "suggested_questions": SUGGESTED_QUESTIONS}
