from __future__ import annotations

from app.agent.schema_pruner import prune_schema


def test_pruner_selects_bridge_tables_via_fk_bfs() -> None:
    # categories 与 refunds 没有直接外键，剪枝器应通过 FK 图自动补全桥接表 products/order_items/orders
    res = prune_schema("统计各商品类目的售后退款金额对比")
    assert "categories" in res.selected_tables
    assert "refunds" in res.selected_tables
    assert "orders" in res.selected_tables
    assert "order_items" in res.selected_tables
    assert "products" in res.selected_tables
    # 剪掉无关的 campaigns / regions / users
    assert "campaigns" not in res.selected_tables
    assert len(res.selected_tables) < 8


def test_pruner_narrow_single_table_query() -> None:
    res = prune_schema("统计不同支付方式的订单量及成交金额占比")
    assert "orders" in res.selected_tables
    assert len(res.selected_tables) <= 3
    assert len(res.few_shots) >= 1


def test_pruner_disabled_returns_all_tables() -> None:
    res = prune_schema("随便看看订单", enable_pruning=False)
    assert len(res.selected_tables) == 8
