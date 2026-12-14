"""
动态 Schema 剪枝与 Few-Shot 范例召回器。

核心思路：
  1. 业务词典 + 字段/表注释词法打分（带逆文档频率加权），计算每张表与用户自然语言问题的相关度。
  2. 外键无向图最短路径（BFS）连通闭包补全：当高分表之间没有直接外键（如 categories 与 refunds）时，
     自动把桥接表（products, order_items, orders）补全进来，避免剪枝过度导致多表 JOIN 断裂。
  3. 同步基于标签与目标表重合度召回 Top-K 个最相关 Few-Shot SQL 范例注入 Prompt，降低上下文噪声。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from app.agent.catalog import (
    FEW_SHOT_EXAMPLES,
    TABLES,
    FewShotExample,
    format_table_ddl,
)


@dataclass
class PruneResult:
    selected_tables: list[str]
    seed_tables: list[str]
    bridge_tables: list[str]
    scores: dict[str, float]
    few_shots: list[FewShotExample]
    ddl_context: str


def _build_fk_graph() -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {name: set() for name in TABLES}
    for name, meta in TABLES.items():
        for _, target_tbl, _ in meta.foreign_keys:
            graph[name].add(target_tbl)
            graph[target_tbl].add(name)
    return graph


FK_GRAPH = _build_fk_graph()


def _shortest_path(start: str, goal: str) -> list[str]:
    if start == goal:
        return [start]
    visited = {start}
    queue: deque[list[str]] = deque([[start]])
    while queue:
        path = queue.popleft()
        curr = path[-1]
        for nxt in sorted(FK_GRAPH.get(curr, ())):
            if nxt == goal:
                return path + [nxt]
            if nxt not in visited:
                visited.add(nxt)
                queue.append(path + [nxt])
    return []


def _score_tables(question: str) -> dict[str, float]:
    q_lower = question.lower()
    scores: dict[str, float] = {name: 0.0 for name in TABLES}

    # 计算关键词出现在多少张表中，做轻量 IDF 加权（独占词权重更高）
    kw_df: dict[str, int] = {}
    for meta in TABLES.values():
        for kw in set(meta.keywords):
            kw_df[kw] = kw_df.get(kw, 0) + 1

    for name, meta in TABLES.items():
        score = 0.0
        # 1. 表名/中文名直接命中
        if name in q_lower or meta.zh_name in question:
            score += 4.5
        # 2. 业务关键词命中（独占关键词得分更高）
        for kw in meta.keywords:
            if kw in q_lower:
                idf_weight = 2.6 / (0.6 + kw_df.get(kw, 1))
                score += idf_weight * (1.2 if len(kw) >= 2 else 0.7)
        # 3. 字段名或注释词命中
        for col in meta.columns:
            if col.name.lower() in q_lower:
                score += 2.2
        scores[name] = round(score, 3)

    return scores


def _select_few_shots(question: str, selected_tables: list[str], top_k: int = 3) -> list[FewShotExample]:
    q_lower = question.lower()
    tbl_set = set(selected_tables)
    scored: list[tuple[float, FewShotExample]] = []

    for ex in FEW_SHOT_EXAMPLES:
        tag_hits = sum(1.5 for tag in ex.tags if tag in q_lower)
        overlap = len(tbl_set & set(ex.tables)) / max(1, len(set(ex.tables)))
        total_score = tag_hits + overlap * 2.0
        scored.append((total_score, ex))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [ex for score, ex in scored[:top_k] if score > 0.5] or [ex for _, ex in scored[: min(2, top_k)]]


def prune_schema(
    question: str,
    max_tables: int = 5,
    few_shot_k: int = 3,
    enable_pruning: bool = True,
) -> PruneResult:
    scores = _score_tables(question)

    if not enable_pruning:
        all_tables = list(TABLES.keys())
        few_shots = _select_few_shots(question, all_tables, top_k=few_shot_k)
        ddl = "\n\n".join(format_table_ddl(TABLES[t]) for t in all_tables)
        return PruneResult(
            selected_tables=all_tables,
            seed_tables=all_tables,
            bridge_tables=[],
            scores=scores,
            few_shots=few_shots,
            ddl_context=ddl,
        )

    # 1. 挑出得分 > 0 的种子表
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    seed_tables = [tbl for tbl, sc in ranked if sc >= 1.2][:max_tables]

    # 兜底：如果自然语言极其泛化导致零命中，默认带入核心交易事实表 orders + users + products
    if not seed_tables:
        seed_tables = ["orders", "order_items", "products"]

    # 2. 外键图 BFS 桥接表补全：确保所有种子表构成连通子图
    selected_set = set(seed_tables)
    bridge_tables: list[str] = []
    if len(seed_tables) >= 2:
        anchor = "orders" if "orders" in selected_set else seed_tables[0]
        for target in list(seed_tables):
            if target == anchor:
                continue
            path = _shortest_path(anchor, target)
            for node in path:
                if node not in selected_set:
                    selected_set.add(node)
                    bridge_tables.append(node)

    # 保持稳定的外键逻辑顺序，方便 LLM 阅读表间关系
    canonical_order = [
        "regions",
        "users",
        "categories",
        "products",
        "campaigns",
        "orders",
        "order_items",
        "refunds",
    ]
    selected_tables = [t for t in canonical_order if t in selected_set]

    few_shots = _select_few_shots(question, selected_tables, top_k=few_shot_k)
    ddl = "\n\n".join(format_table_ddl(TABLES[t]) for t in selected_tables)

    return PruneResult(
        selected_tables=selected_tables,
        seed_tables=seed_tables,
        bridge_tables=bridge_tables,
        scores=scores,
        few_shots=few_shots,
        ddl_context=ddl,
    )
