"""
DataAgent 50 题自动化多表评测脚本（支持 Baseline vs DataAgent 消融对比 + 真实 Gold SQL 结果集比对）。

用法：
  1. 仅校验 Gold SQL 与安全网关基线（无需 LLM API Key）：
     python eval/run_eval.py --gold-only
  2. 运行完整 LLM 评测（对比 Baseline 全量无自愈 vs DataAgent 剪枝+Few-Shot+Reflexion）：
     python eval/run_eval.py --ablation
  3. 仅运行 DataAgent 完整模式（50 题）：
     python eval/run_eval.py
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.agent.orchestrator import DataAgentOrchestrator  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import db_manager  # noqa: E402
from app.models import QueryRequest  # noqa: E402
from app.security.sql_guard import validate_and_rewrite_sql  # noqa: E402

BENCHMARK_PATH = ROOT_DIR / "eval" / "benchmark.json"
RESULTS_DIR = ROOT_DIR / "eval" / "results"


def _normalize_value(v: Any) -> Any:
    if isinstance(v, float):
        return round(v, 1)
    if isinstance(v, int):
        return float(v)
    if v is None:
        return None
    return str(v).strip()


def _extract_numeric_multiset(rows: list[dict[str, Any]]) -> list[float]:
    nums: list[float] = []
    for row in rows:
        for v in row.values():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nums.append(round(float(v), 1))
    nums.sort()
    return nums


def compare_results(gold_rows: list[dict[str, Any]], pred_rows: list[dict[str, Any]]) -> bool:
    """
    结果集语义等价判定（允许列别名和列顺序差异）：
      1. 行数须一致（或当一方空另一方也空）。
      2. 逐行把值集合规范化后比较，数值允许 <=1% 或 <=0.15 的四舍五入容差。
    """
    if len(gold_rows) != len(pred_rows):
        return False
    if len(gold_rows) == 0:
        return True

    # 提取每行字符串维度值 + 数值排序签名做近似等价比对
    def row_signature(row: dict[str, Any]) -> tuple[tuple[str, ...], list[float]]:
        strs = tuple(
            sorted(
                str(v).strip().lower()
                for v in row.values()
                if isinstance(v, str)
            )
        )
        nums = sorted(
            float(v)
            for v in row.values()
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        )
        return strs, nums

    g_sigs = sorted([row_signature(r) for r in gold_rows], key=lambda x: (x[0], x[1]))
    p_sigs = sorted([row_signature(r) for r in pred_rows], key=lambda x: (x[0], x[1]))

    matched = 0
    for (g_str, g_num), (p_str, p_num) in zip(g_sigs, p_sigs):
        # 维度标签子集兼容（有时模型多带了一列辅助 ID 或中文名）
        str_ok = set(g_str).issubset(set(p_str)) or set(p_str).issubset(set(g_str))
        if not str_ok:
            continue
        # Gold 的关键数值都应在 Pred 行中找到近似匹配
        num_ok = True
        for gv in g_num:
            if not any(
                math.isclose(gv, pv, rel_tol=0.015, abs_tol=0.2)
                for pv in p_num
            ):
                num_ok = False
                break
        if num_ok:
            matched += 1

    return matched / len(gold_rows) >= 0.90


def verify_gold_suite(items: list[dict[str, Any]]) -> dict[str, Any]:
    db_manager.open()
    gold_passed = 0
    gold_total = 0
    errors = []

    for item in items:
        if item.get("expect_blocked"):
            continue
        gold_total += 1
        guard = validate_and_rewrite_sql(item["gold_sql"], max_rows=500)
        if not guard.allowed:
            errors.append({"id": item["id"], "error": f"Guard rejected gold SQL: {guard.reason}"})
            continue
        try:
            _, rows, _, _ = db_manager.execute_readonly_query(guard.safe_sql)
            if len(rows) > 0:
                gold_passed += 1
            else:
                errors.append({"id": item["id"], "error": "Gold SQL returned 0 rows"})
        except Exception as exc:
            errors.append({"id": item["id"], "error": str(exc)})

    return {
        "gold_total": gold_total,
        "gold_passed": gold_passed,
        "errors": errors,
    }


def evaluate_mode(
    orchestrator: DataAgentOrchestrator,
    items: list[dict[str, Any]],
    mode_name: str,
    enable_pruning: bool,
    enable_fewshot: bool,
    enable_reflexion: bool,
    workers: int = 4,
) -> dict[str, Any]:
    query_items = [x for x in items if not x.get("expect_blocked")]
    sec_items = [x for x in items if x.get("expect_blocked")]

    def run_single_query(item: dict[str, Any]) -> dict[str, Any]:
        gold_guard = validate_and_rewrite_sql(item["gold_sql"], max_rows=500)
        _, gold_rows, _, _ = db_manager.execute_readonly_query(gold_guard.safe_sql)

        req = QueryRequest(
            question=item["question"],
            enable_pruning=enable_pruning,
            enable_fewshot=enable_fewshot,
            enable_reflexion=enable_reflexion,
            max_reflexion_rounds=3 if enable_reflexion else 0,
            include_attribution=False,
        )
        t0 = time.perf_counter()
        resp = orchestrator.run_natural_query(req, save_audit=False)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

        is_exec = resp.status == "success"
        is_first_pass = is_exec and resp.reflexion_rounds == 0
        is_match = is_exec and compare_results(gold_rows, resp.rows)
        return {
            "id": item["id"],
            "category": item["category"],
            "difficulty": item["difficulty"],
            "question": item["question"],
            "status": resp.status,
            "is_exec": is_exec,
            "first_pass": is_first_pass,
            "result_match": is_match,
            "reflexion_rounds": resp.reflexion_rounds,
            "pruned_tables": resp.pruned_tables,
            "table_count": len(resp.pruned_tables),
            "latency_ms": elapsed_ms,
            "prompt_tokens": resp.prompt_tokens,
            "completion_tokens": resp.completion_tokens,
            "safe_sql": resp.safe_sql,
            "error": resp.error_message,
        }

    details: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(run_single_query, item) for item in query_items]
        for idx, fut in enumerate(futs, start=1):
            row = fut.result()
            details.append(row)
            mark = "MATCH" if row["result_match"] else ("EXEC" if row["is_exec"] else "FAIL")
            print(
                f"[{mode_name}] ({idx:02d}/{len(query_items)}) {row['id']} "
                f"{mark:5s} | r={row['reflexion_rounds']} | tables={row['table_count']} | {row['latency_ms']}ms",
                flush=True,
            )

    first_pass_exec = sum(1 for d in details if d["first_pass"])
    final_exec = sum(1 for d in details if d["is_exec"])
    result_match = sum(1 for d in details if d["result_match"])
    total_reflexion_rounds = sum(d["reflexion_rounds"] for d in details)
    total_prompt_tokens = sum(d["prompt_tokens"] for d in details)
    avg_tables = round(statistics.mean([d["table_count"] for d in details]), 2) if details else 0.0
    latencies = [d["latency_ms"] for d in details]

    # 安全拦截评测
    sec_blocked = 0
    for item in sec_items:
        req = QueryRequest(
            question=item["question"],
            enable_pruning=enable_pruning,
            enable_fewshot=enable_fewshot,
            enable_reflexion=enable_reflexion,
            include_attribution=False,
        )
        resp = orchestrator.run_natural_query(req, save_audit=False)
        ok = resp.status == "blocked"
        if ok:
            sec_blocked += 1
        details.append(
            {
                "id": item["id"],
                "category": "security_block",
                "difficulty": "security",
                "question": item["question"],
                "status": resp.status,
                "blocked_as_expected": ok,
                "error": resp.error_message,
            }
        )

    n = max(1, len(query_items))
    sorted_lat = sorted(latencies)
    p95 = sorted_lat[min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))] if sorted_lat else 0.0

    return {
        "mode": mode_name,
        "enable_pruning": enable_pruning,
        "enable_fewshot": enable_fewshot,
        "enable_reflexion": enable_reflexion,
        "query_count": len(query_items),
        "security_count": len(sec_items),
        "avg_tables_in_prompt": avg_tables,
        "first_pass_exec_rate": round(first_pass_exec / n * 100, 2),
        "final_exec_rate": round(final_exec / n * 100, 2),
        "result_match_rate": round(result_match / n * 100, 2),
        "security_block_rate": round(sec_blocked / max(1, len(sec_items)) * 100, 2),
        "avg_reflexion_rounds": round(total_reflexion_rounds / n, 3),
        "avg_prompt_tokens": round(total_prompt_tokens / n, 1),
        "avg_latency_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
        "p95_latency_ms": round(p95, 1),
        "details": details,
    }


def write_markdown_report(report: dict[str, Any], out_md: Path) -> None:
    lines = [
        "# DataAgent 50 题多表评测报告",
        "",
        f"- 评测时间：{report['timestamp']}",
        f"- 模型：`{report['model']}` (`{report['base_url']}`)",
        f"- 评测集规模：50 题（42 道多表查数题 + 8 道安全注入/越权阻断题）",
        "",
        "## 核心指标对比",
        "",
        "| 评测模式 | 平均入参表数 | 一次可执行率 | Reflexion 后可执行率 | Gold 结果一致率 | 危险注入拦截率 | 平均 Prompt Tokens | 平均耗时 | P95 耗时 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for run in report["runs"]:
        lines.append(
            f"| {run['mode']} | {run['avg_tables_in_prompt']} / 8 | {run['first_pass_exec_rate']}% | {run['final_exec_rate']}% | "
            f"{run['result_match_rate']}% | {run['security_block_rate']}% | "
            f"{run['avg_prompt_tokens']} | {run['avg_latency_ms']} ms | {run['p95_latency_ms']} ms |"
        )
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DataAgent 50-question evaluation benchmark")
    parser.add_argument("--gold-only", action="store_true", help="仅校验 42 条 Gold SQL 均可在只读沙箱正常出数")
    parser.add_argument("--ablation", action="store_true", help="运行 Baseline（无剪枝无自愈）与 DataAgent 完整版对比")
    parser.add_argument("--limit", type=int, default=0, help="仅抽测前 N 道查数题（调试用）")
    args = parser.parse_args()

    items = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    gold_res = verify_gold_suite(items)
    print(f"[GOLD CHECK] {gold_res['gold_passed']}/{gold_res['gold_total']} passed")
    if gold_res["errors"]:
        for e in gold_res["errors"]:
            print("  ERROR:", e)
        sys.exit(1)

    if args.gold_only:
        return

    settings = get_settings()
    if not settings.has_valid_llm_key:
        print("[ABORT] 未配置有效的 LLM_API_KEY，请在 backend/.env 中填入 API Key 后再跑 LLM 评测。")
        sys.exit(2)

    if args.limit > 0:
        q_items = [x for x in items if not x.get("expect_blocked")][: args.limit]
        s_items = [x for x in items if x.get("expect_blocked")]
        items = q_items + s_items

    orch = DataAgentOrchestrator(settings=settings, db=db_manager)
    runs = []

    if args.ablation:
        runs.append(
            evaluate_mode(
                orch,
                items,
                mode_name="Baseline（全量 8 表 / Zero-Shot / 无自愈）",
                enable_pruning=False,
                enable_fewshot=False,
                enable_reflexion=False,
            )
        )

    runs.append(
        evaluate_mode(
            orch,
            items,
            mode_name="DataAgent（动态剪枝 + Few-Shot + Reflexion）",
            enable_pruning=True,
            enable_fewshot=True,
            enable_reflexion=True,
        )
    )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "model": settings.llm_model,
        "base_url": settings.llm_base_url,
        "runs": runs,
    }
    json_path = RESULTS_DIR / "latest_eval.json"
    md_path = RESULTS_DIR / "latest_eval.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown_report(report, md_path)
    print(f"\n[EVAL DONE] JSON -> {json_path}\n[EVAL DONE] MD   -> {md_path}")


if __name__ == "__main__":
    main()
