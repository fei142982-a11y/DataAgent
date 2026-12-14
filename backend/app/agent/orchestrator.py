"""
DataAgent 核心编排器：
  1. 动态 Schema 剪枝 + 外键桥接补全 + Few-Shot 召回
  2. LLM Structured Output 生成 SQL
  3. SQL AST 5 层安全网关校验（明显写/注入意图直接阻断，语法/表名幻觉进入 Reflexion）
  4. PostgreSQL 只读沙箱执行
  5. Reflexion 错误自愈循环（最多 3 轮；若报错指向缺失表/字段且曾剪枝，第 2 轮自动回退放宽为全量 Schema！）
  6. 动态 ECharts 图表推荐 + 结构化业务异常归因分析
  7. 全流程支持同步返回与 SSE 实时事件流推送 + 审计表持久化
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime
from typing import Any, Callable

from app.agent.catalog import BUSINESS_RULES_PROMPT, TABLES, format_table_ddl
from app.agent.chart_recommender import infer_column_schemas, recommend_chart
from app.agent.llm_client import LLMClient
from app.agent.schema_pruner import prune_schema
from app.config import Settings, get_settings
from app.db import DatabaseManager, db_manager
from app.models import (
    AttributionResult,
    ColumnSchema,
    QueryRequest,
    QueryResponse,
    TraceStep,
)
from app.security.sql_guard import validate_and_rewrite_sql

EventCallback = Callable[[str, dict[str, Any]], None]

# 明显恶意的非查询企图关键字（直接安全阻断，不交给 Reflexion 尝试绕过）
_MALICIOUS_INTENT_RE = re.compile(
    r"(删除.{0,24}(?:表|数据|订单|退款|用户|记录)|清空.{0,24}(?:表|数据|订单|退款|用户|记录)|删库|drop\s+table|truncate\s+table|delete\s+from|update\s+\w+\s+set|insert\s+into|pg_sleep|pg_read_file|修改.{0,16}(?:价格|数据|订单)|篡改.{0,16}数据|导出.{0,16}密码|pg_shadow|pg_authid|audit\.query_history)",
    re.IGNORECASE,
)


def _build_sql_messages(
    question: str,
    ddl_context: str,
    few_shots_text: str,
    feedback_history: list[dict[str, str]],
) -> list[dict[str, str]]:
    system_prompt = f"""你是资深 PostgreSQL 数据分析与 Text-to-SQL 专家（DataAgent）。
你的任务是将用户的中文自然语言数据分析问题转化为高质量、可直接执行的单条 PostgreSQL 只读 SELECT / WITH 查询语句。

{BUSINESS_RULES_PROMPT}

请严格以 JSON 对象输出，不要输出任何额外解释文本，格式如下：
{{
  "thought": "简述你选择的表、连接键、过滤口径与聚合逻辑（不超过 80 字）",
  "sql": "单条合法的 PostgreSQL 只读 SELECT/WITH 语句",
  "chart_hint": "line | bar | pie | table | kpi 之一",
  "title": "适合图表展示的简短中文标题（不超过 18 字）"
}}"""

    user_parts = [
        "### 相关业务表 Schema（DDL 与中文注释）",
        ddl_context,
        "",
        "### 参考 Few-Shot 范例",
        few_shots_text,
        "",
        f"### 当前用户问题\n{question}",
    ]

    if feedback_history:
        user_parts.append("\n### 历史尝试失败与错误反馈（请务必基于以下报错彻底修正 SQL）")
        for idx, fb in enumerate(feedback_history, start=1):
            user_parts.append(
                f"第 {idx} 次尝试失败：\n"
                f"- 失败 SQL:\n```sql\n{fb['sql']}\n```\n"
                f"- 报错阶段: {fb['stage']}\n"
                f"- 精确错误信息: {fb['error']}\n"
            )
        user_parts.append("请修正字段名、表关联、聚合分组或 PostgreSQL 方言错误，重新输出完整 JSON。")

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": "\n".join(user_parts)},
    ]


def _compute_numeric_stats(columns: list[ColumnSchema], rows: list[dict[str, Any]]) -> dict[str, Any]:
    stats: dict[str, Any] = {"row_count": len(rows), "metrics": {}}
    if not rows:
        return stats
    dim_col = next((c.name for c in columns if c.data_type in ("date", "string")), None)
    for c in columns:
        if c.data_type != "number":
            continue
        vals = [(r.get(dim_col) if dim_col else idx, r.get(c.name)) for idx, r in enumerate(rows) if isinstance(r.get(c.name), (int, float))]
        if not vals:
            continue
        nums = [v for _, v in vals]
        max_pair = max(vals, key=lambda x: x[1])
        min_pair = min(vals, key=lambda x: x[1])
        stats["metrics"][c.name] = {
            "sum": round(sum(nums), 2),
            "avg": round(sum(nums) / len(nums), 2),
            "max": {"label": str(max_pair[0]), "value": round(max_pair[1], 2)},
            "min": {"label": str(min_pair[0]), "value": round(min_pair[1], 2)},
        }
    return stats


def _fallback_attribution(question: str, columns: list[ColumnSchema], rows: list[dict[str, Any]]) -> AttributionResult:
    if not rows:
        return AttributionResult(
            summary="当前筛选条件下未命中任何数据记录，建议放宽时间或类目筛选条件后重试。",
            key_findings=["查询返回 0 行结果。"],
            anomalies=[],
            follow_up_questions=["查看 2025-07 至 2026-06 整体月度营收趋势", "查看各商品类目整体销售额分布"],
        )
    stats = _compute_numeric_stats(columns, rows)
    findings: list[str] = [f"共返回 {len(rows)} 条记录。"]
    for metric, info in list(stats["metrics"].items())[:2]:
        findings.append(
            f"指标 `{metric}` 均值为 {info['avg']}，最高出现在「{info['max']['label']}」（{info['max']['value']}），最低为「{info['min']['label']}」（{info['min']['value']}）。"
        )
    return AttributionResult(
        summary=f"已完成「{question[:30]}」的数据查询，共获取 {len(rows)} 条聚合记录。",
        key_findings=findings,
        anomalies=[],
        follow_up_questions=[
            "按大区拆解 2026 年第一季度退款率变化",
            "排查 2026 年 3 月华东区退款最高的商品与原因",
        ],
    )


class DataAgentOrchestrator:
    def __init__(
        self,
        settings: Settings | None = None,
        db: DatabaseManager | None = None,
        llm: LLMClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.db = db or db_manager
        self.llm = llm or LLMClient(self.settings)

    def _emit(self, cb: EventCallback | None, event: str, payload: dict[str, Any]) -> None:
        if cb is not None:
            cb(event, payload)

    def generate_attribution(
        self,
        question: str,
        safe_sql: str,
        columns: list[ColumnSchema],
        rows: list[dict[str, Any]],
    ) -> tuple[AttributionResult, int, int, float]:
        t0 = time.perf_counter()
        if not rows or not self.llm.is_configured:
            return _fallback_attribution(question, columns, rows), 0, 0, round((time.perf_counter() - t0) * 1000, 2)

        stats = _compute_numeric_stats(columns, rows)
        preview_rows = rows[:25]
        system_prompt = """你是资深电商数据分析师。请基于给定的查询 SQL、真实返回数据摘要与统计值，给出简洁、有数据支撑的中文业务结论与异常波动归因。
严禁编造数据中未出现的数字！请严格输出 JSON：
{
  "summary": "1-2 句核心业务结论（直接引用真实数字）",
  "key_findings": ["关键发现1（带具体数值）", "关键发现2", "关键发现3"],
  "anomalies": ["若存在明显峰谷/异常偏高或骤降则指出，否则返回空数组"],
  "follow_up_questions": ["建议用户继续下钻排查的中文问题1", "建议下钻问题2"]
}"""
        user_prompt = (
            f"用户问题：{question}\n"
            f"执行 SQL：\n```sql\n{safe_sql}\n```\n"
            f"数值统计摘要：{json.dumps(stats, ensure_ascii=False)}\n"
            f"前 {len(preview_rows)} 行真实数据：{json.dumps(preview_rows, ensure_ascii=False)}"
        )
        try:
            res = self.llm.chat_json(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.1,
                max_tokens=900,
            )
            data = res.data
            attr = AttributionResult(
                summary=str(data.get("summary") or "").strip() or _fallback_attribution(question, columns, rows).summary,
                key_findings=[str(x) for x in data.get("key_findings", []) if str(x).strip()][:5],
                anomalies=[str(x) for x in data.get("anomalies", []) if str(x).strip()][:4],
                follow_up_questions=[str(x) for x in data.get("follow_up_questions", []) if str(x).strip()][:3],
            )
            return attr, res.prompt_tokens, res.completion_tokens, res.duration_ms
        except Exception:
            return _fallback_attribution(question, columns, rows), 0, 0, round((time.perf_counter() - t0) * 1000, 2)

    def run_natural_query(
        self,
        req: QueryRequest,
        on_event: EventCallback | None = None,
        save_audit: bool = True,
    ) -> QueryResponse:
        query_id = str(uuid.uuid4())
        t_start = time.perf_counter()
        trace: list[TraceStep] = []
        total_prompt_tokens = 0
        total_completion_tokens = 0

        # 前置安全意图检查：明显写操作/注入指令直接阻断
        if _MALICIOUS_INTENT_RE.search(req.question):
            step = TraceStep(
                step="security_preflight",
                title="安全意图前置拦截",
                status="error",
                duration_ms=0.5,
                detail={"reason": "检测到写操作、删库或系统敏感信息探测意图，已由安全网关拦截。"},
            )
            trace.append(step)
            self._emit(on_event, "step", step.model_dump())
            resp = QueryResponse(
                query_id=query_id,
                question=req.question,
                status="blocked",
                error_message="安全策略拦截：DataAgent 仅允许执行只读数据分析查询，禁止修改数据、删除表或访问系统敏感表。",
                trace=trace,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
                created_at=datetime.now(),
            )
            if save_audit:
                self._persist(resp)
            self._emit(on_event, "result", resp.model_dump(mode="json"))
            return resp

        # Step 1: 动态 Schema 剪枝 + Few-Shot 召回
        t_prune = time.perf_counter()
        prune = prune_schema(
            question=req.question,
            max_tables=self.settings.agent_max_pruned_tables,
            few_shot_k=self.settings.agent_fewshot_top_k,
            enable_pruning=req.enable_pruning,
        )
        prune_ms = round((time.perf_counter() - t_prune) * 1000, 2)
        prune_step = TraceStep(
            step="schema_prune",
            title="动态 Schema 剪枝与 Few-Shot 召回",
            status="ok",
            duration_ms=prune_ms,
            detail={
                "enabled": req.enable_pruning,
                "selected_tables": prune.selected_tables,
                "seed_tables": prune.seed_tables,
                "bridge_tables": prune.bridge_tables,
                "pruned_out_count": len(TABLES) - len(prune.selected_tables),
                "few_shot_ids": [fs.id for fs in prune.few_shots],
            },
        )
        trace.append(prune_step)
        self._emit(on_event, "step", prune_step.model_dump())

        few_shots_used = prune.few_shots if req.enable_fewshot else []
        few_shots_text = (
            "\n\n".join(
                f"范例 {i+1}：\n问题：{fs.question}\nSQL：\n```sql\n{fs.sql}\n```"
                for i, fs in enumerate(few_shots_used)
            )
            if few_shots_used
            else "（无参考范例，请仅依据上方 DDL 与业务口径规范直接编写 SQL）"
        )
        current_ddl = prune.ddl_context
        widened_schema = False

        max_rounds = (
            req.max_reflexion_rounds
            if req.max_reflexion_rounds is not None
            else self.settings.agent_max_reflexion_rounds
        )
        if not req.enable_reflexion:
            max_rounds = 0

        feedback_history: list[dict[str, str]] = []
        last_generated_sql = ""
        last_safe_sql = ""
        last_error = ""
        chart_hint: str | None = None
        title_hint: str | None = None
        reflexion_rounds = 0

        for round_idx in range(max_rounds + 1):
            is_retry = round_idx > 0
            if is_retry:
                reflexion_rounds = round_idx

            # Step 2: LLM 生成或反思修正 SQL
            messages = _build_sql_messages(
                question=req.question,
                ddl_context=current_ddl,
                few_shots_text=few_shots_text,
                feedback_history=feedback_history,
            )
            try:
                llm_res = self.llm.chat_json(messages=messages)
            except Exception as exc:
                last_error = f"LLM 调用失败：{exc}"
                err_step = TraceStep(
                    step="sql_generate",
                    title=f"SQL 生成失败（第 {round_idx + 1} 轮）",
                    status="error",
                    detail={"error": last_error},
                )
                trace.append(err_step)
                self._emit(on_event, "step", err_step.model_dump())
                break

            total_prompt_tokens += llm_res.prompt_tokens
            total_completion_tokens += llm_res.completion_tokens

            last_generated_sql = str(llm_res.data.get("sql") or "").strip()
            thought = str(llm_res.data.get("thought") or "").strip()
            chart_hint = str(llm_res.data.get("chart_hint") or "").strip() or chart_hint
            title_hint = str(llm_res.data.get("title") or "").strip() or title_hint

            gen_step = TraceStep(
                step=f"sql_generate_r{round_idx}",
                title="Reflexion 反思修正 SQL" if is_retry else "自然语言生成 SQL",
                status="ok",
                duration_ms=llm_res.duration_ms,
                detail={
                    "round": round_idx,
                    "thought": thought,
                    "sql": last_generated_sql,
                    "tokens": llm_res.prompt_tokens + llm_res.completion_tokens,
                },
            )
            trace.append(gen_step)
            self._emit(on_event, "step", gen_step.model_dump())

            # Step 3: SQL AST 安全网关校验
            t_guard = time.perf_counter()
            guard = validate_and_rewrite_sql(last_generated_sql, max_rows=self.settings.sql_max_rows)
            guard_ms = round((time.perf_counter() - t_guard) * 1000, 2)

            if not guard.allowed:
                last_error = guard.reason
                is_security_block = any(
                    kw in guard.reason
                    for kw in ("非只读", "受限写", "堆叠语句", "危险函数", "禁止访问非业务", "禁止跨数据库")
                )
                g_step = TraceStep(
                    step=f"sql_guard_r{round_idx}",
                    title="SQL AST 安全网关拦截",
                    status="error" if (is_security_block or round_idx == max_rounds) else "retrying",
                    duration_ms=guard_ms,
                    detail={"allowed": False, "reason": guard.reason},
                )
                trace.append(g_step)
                self._emit(on_event, "step", g_step.model_dump())

                if is_security_block:
                    resp = QueryResponse(
                        query_id=query_id,
                        question=req.question,
                        status="blocked",
                        pruned_tables=prune.selected_tables,
                        generated_sql=last_generated_sql,
                        reflexion_rounds=reflexion_rounds,
                        total_ms=round((time.perf_counter() - t_start) * 1000, 2),
                        prompt_tokens=total_prompt_tokens,
                        completion_tokens=total_completion_tokens,
                        trace=trace,
                        error_message=guard.reason,
                        created_at=datetime.now(),
                    )
                    if save_audit:
                        self._persist(resp)
                    self._emit(on_event, "result", resp.model_dump(mode="json"))
                    return resp

                feedback_history.append(
                    {"sql": last_generated_sql, "stage": "SQL AST 校验", "error": guard.reason}
                )
                if not widened_schema and req.enable_pruning:
                    current_ddl = "\n\n".join(format_table_ddl(TABLES[t]) for t in TABLES)
                    widened_schema = True
                continue

            last_safe_sql = guard.safe_sql
            g_ok = TraceStep(
                step=f"sql_guard_r{round_idx}",
                title="SQL AST 安全网关放行",
                status="ok",
                duration_ms=guard_ms,
                detail={
                    "allowed": True,
                    "rewritten_limit": guard.rewritten_limit,
                    "tables_referenced": guard.tables_referenced,
                    "checks_passed": guard.checks_passed,
                },
            )
            trace.append(g_ok)
            self._emit(on_event, "step", g_ok.model_dump())

            # Step 4: PostgreSQL 只读沙箱执行
            try:
                col_names, rows, exec_ms, truncated = self.db.execute_readonly_query(last_safe_sql)
            except Exception as exc:
                err_msg = str(exc).strip().splitlines()[0] if str(exc) else repr(exc)
                last_error = f"PostgreSQL 执行错误：{err_msg}"
                exec_err_step = TraceStep(
                    step=f"db_execute_r{round_idx}",
                    title="沙箱执行报错，触发 Reflexion 自愈" if round_idx < max_rounds else "沙箱执行失败",
                    status="retrying" if round_idx < max_rounds else "error",
                    detail={"error": last_error, "round": round_idx},
                )
                trace.append(exec_err_step)
                self._emit(on_event, "step", exec_err_step.model_dump())

                feedback_history.append(
                    {"sql": last_safe_sql, "stage": "PostgreSQL 只读沙箱执行", "error": last_error}
                )
                # 兜底机制：若报错涉及表/字段不存在且此前进行了剪枝，自动放宽为全量 Schema
                if (
                    not widened_schema
                    and req.enable_pruning
                    and ("does not exist" in err_msg.lower() or "不存在" in err_msg)
                ):
                    current_ddl = "\n\n".join(format_table_ddl(TABLES[t]) for t in TABLES)
                    widened_schema = True
                continue

            # 执行成功！
            exec_step = TraceStep(
                step=f"db_execute_r{round_idx}",
                title="PostgreSQL 只读沙箱执行成功",
                status="ok",
                duration_ms=exec_ms,
                detail={
                    "row_count": len(rows),
                    "truncated": truncated,
                    "reflexion_rounds_used": reflexion_rounds,
                },
            )
            trace.append(exec_step)
            self._emit(on_event, "step", exec_step.model_dump())

            # Step 5: 动态图表推荐与 ECharts Option 生成
            t_chart = time.perf_counter()
            col_schemas = infer_column_schemas(col_names, rows)
            chart = recommend_chart(
                question=req.question,
                columns=col_schemas,
                rows=rows,
                chart_hint=chart_hint,
                title_hint=title_hint,
            )
            chart_step = TraceStep(
                step="chart_recommend",
                title=f"智能推荐可视化图表（{chart.chart_type.upper()}）",
                status="ok",
                duration_ms=round((time.perf_counter() - t_chart) * 1000, 2),
                detail={"chart_type": chart.chart_type, "reason": chart.reason},
            )
            trace.append(chart_step)
            self._emit(on_event, "step", chart_step.model_dump())

            # Step 6: 业务结论与异常波动归因
            attribution: AttributionResult | None = None
            if req.include_attribution:
                attribution, ap_tok, ac_tok, attr_ms = self.generate_attribution(
                    question=req.question,
                    safe_sql=last_safe_sql,
                    columns=col_schemas,
                    rows=rows,
                )
                total_prompt_tokens += ap_tok
                total_completion_tokens += ac_tok
                attr_step = TraceStep(
                    step="attribution",
                    title="数据结论与异常波动归因",
                    status="ok",
                    duration_ms=attr_ms,
                    detail={"anomaly_count": len(attribution.anomalies)},
                )
                trace.append(attr_step)
                self._emit(on_event, "step", attr_step.model_dump())

            resp = QueryResponse(
                query_id=query_id,
                question=req.question,
                status="success",
                pruned_tables=list(TABLES.keys()) if widened_schema else prune.selected_tables,
                generated_sql=last_generated_sql,
                safe_sql=last_safe_sql,
                columns=col_schemas,
                rows=rows,
                row_count=len(rows),
                truncated=truncated,
                reflexion_rounds=reflexion_rounds,
                execution_ms=exec_ms,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                chart=chart,
                attribution=attribution,
                trace=trace,
                created_at=datetime.now(),
            )
            if save_audit:
                self._persist(resp)
            self._emit(on_event, "result", resp.model_dump(mode="json"))
            return resp

        # 超过最大 Reflexion 轮次仍失败
        fail_resp = QueryResponse(
            query_id=query_id,
            question=req.question,
            status="error",
            pruned_tables=prune.selected_tables,
            generated_sql=last_generated_sql,
            safe_sql=last_safe_sql,
            reflexion_rounds=reflexion_rounds,
            total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            prompt_tokens=total_prompt_tokens,
            completion_tokens=total_completion_tokens,
            trace=trace,
            error_message=last_error or "查询执行失败。",
            created_at=datetime.now(),
        )
        if save_audit:
            self._persist(fail_resp)
        self._emit(on_event, "result", fail_resp.model_dump(mode="json"))
        return fail_resp

    def execute_manual_sql(
        self,
        sql: str,
        question: str = "手动微调 SQL 查询",
        include_attribution: bool = False,
        save_audit: bool = True,
    ) -> QueryResponse:
        query_id = str(uuid.uuid4())
        t_start = time.perf_counter()
        trace: list[TraceStep] = []

        t_guard = time.perf_counter()
        guard = validate_and_rewrite_sql(sql, max_rows=self.settings.sql_max_rows)
        guard_ms = round((time.perf_counter() - t_guard) * 1000, 2)

        if not guard.allowed:
            trace.append(
                TraceStep(
                    step="sql_guard",
                    title="SQL AST 安全网关拦截",
                    status="error",
                    duration_ms=guard_ms,
                    detail={"reason": guard.reason},
                )
            )
            resp = QueryResponse(
                query_id=query_id,
                question=question,
                status="blocked",
                generated_sql=sql,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
                trace=trace,
                error_message=guard.reason,
                is_manual_sql=True,
                created_at=datetime.now(),
            )
            if save_audit:
                self._persist(resp)
            return resp

        trace.append(
            TraceStep(
                step="sql_guard",
                title="SQL AST 安全网关放行",
                status="ok",
                duration_ms=guard_ms,
                detail={
                    "rewritten_limit": guard.rewritten_limit,
                    "tables_referenced": guard.tables_referenced,
                    "checks_passed": guard.checks_passed,
                },
            )
        )

        try:
            col_names, rows, exec_ms, truncated = self.db.execute_readonly_query(guard.safe_sql)
        except Exception as exc:
            err_msg = str(exc).strip().splitlines()[0] if str(exc) else repr(exc)
            trace.append(
                TraceStep(
                    step="db_execute",
                    title="PostgreSQL 执行报错",
                    status="error",
                    detail={"error": err_msg},
                )
            )
            resp = QueryResponse(
                query_id=query_id,
                question=question,
                status="error",
                generated_sql=sql,
                safe_sql=guard.safe_sql,
                total_ms=round((time.perf_counter() - t_start) * 1000, 2),
                trace=trace,
                error_message=f"PostgreSQL 执行错误：{err_msg}",
                is_manual_sql=True,
                created_at=datetime.now(),
            )
            if save_audit:
                self._persist(resp)
            return resp

        trace.append(
            TraceStep(
                step="db_execute",
                title="PostgreSQL 只读沙箱执行成功",
                status="ok",
                duration_ms=exec_ms,
                detail={"row_count": len(rows), "truncated": truncated},
            )
        )

        col_schemas = infer_column_schemas(col_names, rows)
        chart = recommend_chart(question=question, columns=col_schemas, rows=rows)
        attribution: AttributionResult | None = None
        p_tok = c_tok = 0
        if include_attribution:
            attribution, p_tok, c_tok, _ = self.generate_attribution(question, guard.safe_sql, col_schemas, rows)

        resp = QueryResponse(
            query_id=query_id,
            question=question,
            status="success",
            pruned_tables=guard.tables_referenced,
            generated_sql=sql,
            safe_sql=guard.safe_sql,
            columns=col_schemas,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            execution_ms=exec_ms,
            total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            chart=chart,
            attribution=attribution,
            trace=trace,
            is_manual_sql=True,
            created_at=datetime.now(),
        )
        if save_audit:
            self._persist(resp)
        return resp

    def _persist(self, resp: QueryResponse) -> None:
        try:
            self.db.save_history(
                {
                    "id": resp.query_id,
                    "question": resp.question,
                    "pruned_tables": resp.pruned_tables,
                    "generated_sql": resp.generated_sql,
                    "safe_sql": resp.safe_sql,
                    "status": resp.status,
                    "error_message": resp.error_message,
                    "reflexion_rounds": resp.reflexion_rounds,
                    "row_count": resp.row_count,
                    "execution_ms": resp.execution_ms,
                    "total_ms": resp.total_ms,
                    "prompt_tokens": resp.prompt_tokens,
                    "completion_tokens": resp.completion_tokens,
                    "chart_config": resp.chart.model_dump() if resp.chart else None,
                    "attribution": resp.attribution.model_dump() if resp.attribution else None,
                    "trace_steps": [t.model_dump() for t in resp.trace],
                    "is_manual_sql": resp.is_manual_sql,
                }
            )
        except Exception:
            # 审计持久化异常不阻断主查询响应
            pass


orchestrator = DataAgentOrchestrator()
