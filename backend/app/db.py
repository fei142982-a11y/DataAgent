from __future__ import annotations

import json
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import Settings, get_settings


def _serialize_cell(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    return value


class DatabaseManager:
    """
    物理双账号连接池管理器：
      - readonly_pool: 绑定 dataagent_ro（仅 analytics 只读权限），每次查询额外加 READ ONLY 事务与语句超时锁。
      - audit_pool: 绑定 dataagent_audit，仅读写 audit.query_history 审计表。
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.readonly_pool: ConnectionPool | None = None
        self.audit_pool: ConnectionPool | None = None

    def open(self) -> None:
        if self.readonly_pool is None:
            self.readonly_pool = ConnectionPool(
                conninfo=self.settings.pg_readonly_dsn,
                min_size=1,
                max_size=8,
                timeout=10.0,
                open=True,
                kwargs={"autocommit": False, "connect_timeout": 5},
            )
        if self.audit_pool is None:
            self.audit_pool = ConnectionPool(
                conninfo=self.settings.pg_audit_dsn,
                min_size=1,
                max_size=4,
                timeout=10.0,
                open=True,
                kwargs={"autocommit": False, "connect_timeout": 5},
            )

    def close(self) -> None:
        if self.readonly_pool is not None:
            self.readonly_pool.close()
            self.readonly_pool = None
        if self.audit_pool is not None:
            self.audit_pool.close()
            self.audit_pool = None

    def ensure_open(self) -> None:
        if self.readonly_pool is None or self.audit_pool is None:
            self.open()

    def health_check(self) -> dict[str, Any]:
        self.ensure_open()
        assert self.readonly_pool is not None
        assert self.audit_pool is not None
        with self.readonly_pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_user, COUNT(*) FROM analytics.orders;")
                ro_user, order_count = cur.fetchone()
        with self.audit_pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_user, COUNT(*) FROM audit.query_history;")
                audit_user, history_count = cur.fetchone()
        return {
            "postgres": "ok",
            "readonly_user": ro_user,
            "audit_user": audit_user,
            "orders_count": int(order_count),
            "history_count": int(history_count),
        }

    def execute_readonly_query(
        self,
        sql: str,
        timeout_ms: int | None = None,
        max_rows: int | None = None,
    ) -> tuple[list[str], list[dict[str, Any]], float, bool]:
        """在只读事务 + 语句超时沙箱内执行已通过 AST 校验的 SQL。"""
        self.ensure_open()
        assert self.readonly_pool is not None

        effective_timeout = timeout_ms or self.settings.sql_statement_timeout_ms
        effective_max = max_rows or self.settings.sql_max_rows

        t0 = time.perf_counter()
        with self.readonly_pool.connection() as conn:
            try:
                with conn.cursor(row_factory=dict_row) as cur:
                    # 内核级兜底：强制只读事务 + 锁超时 + 语句执行超时 + 锁定 search_path
                    cur.execute("SET TRANSACTION READ ONLY;")
                    cur.execute(f"SET LOCAL statement_timeout = '{int(effective_timeout)}ms';")
                    cur.execute("SET LOCAL lock_timeout = '1000ms';")
                    cur.execute("SET LOCAL search_path TO analytics;")

                    cur.execute(sql)
                    if cur.description is None:
                        conn.rollback()
                        return [], [], round((time.perf_counter() - t0) * 1000, 2), False

                    col_names = [desc.name for desc in cur.description]
                    fetched = cur.fetchmany(effective_max + 1)
                    truncated = len(fetched) > effective_max
                    if truncated:
                        fetched = fetched[:effective_max]

                    rows = [
                        {k: _serialize_cell(v) for k, v in row.items()}
                        for row in fetched
                    ]
                conn.rollback()  # 只读查询显式回滚，永不留未提交事务
            except Exception:
                conn.rollback()
                raise

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return col_names, rows, elapsed_ms, truncated

    def save_history(self, record: dict[str, Any]) -> None:
        self.ensure_open()
        assert self.audit_pool is not None
        with self.audit_pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO audit.query_history (
                        id, question, pruned_tables, generated_sql, safe_sql,
                        status, error_message, reflexion_rounds, row_count,
                        execution_ms, total_ms, prompt_tokens, completion_tokens,
                        chart_config, attribution, trace_steps, is_manual_sql
                    )
                    VALUES (
                        %(id)s, %(question)s, %(pruned_tables)s::jsonb, %(generated_sql)s, %(safe_sql)s,
                        %(status)s, %(error_message)s, %(reflexion_rounds)s, %(row_count)s,
                        %(execution_ms)s, %(total_ms)s, %(prompt_tokens)s, %(completion_tokens)s,
                        %(chart_config)s::jsonb, %(attribution)s::jsonb, %(trace_steps)s::jsonb, %(is_manual_sql)s
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        attribution = EXCLUDED.attribution,
                        chart_config = EXCLUDED.chart_config,
                        trace_steps = EXCLUDED.trace_steps;
                    """,
                    {
                        "id": record["id"],
                        "question": record["question"],
                        "pruned_tables": json.dumps(record.get("pruned_tables", []), ensure_ascii=False),
                        "generated_sql": record.get("generated_sql", ""),
                        "safe_sql": record.get("safe_sql", ""),
                        "status": record["status"],
                        "error_message": record.get("error_message"),
                        "reflexion_rounds": record.get("reflexion_rounds", 0),
                        "row_count": record.get("row_count", 0),
                        "execution_ms": record.get("execution_ms", 0.0),
                        "total_ms": record.get("total_ms", 0.0),
                        "prompt_tokens": record.get("prompt_tokens", 0),
                        "completion_tokens": record.get("completion_tokens", 0),
                        "chart_config": json.dumps(record["chart_config"], ensure_ascii=False)
                        if record.get("chart_config") is not None
                        else None,
                        "attribution": json.dumps(record["attribution"], ensure_ascii=False)
                        if record.get("attribution") is not None
                        else None,
                        "trace_steps": json.dumps(record.get("trace_steps", []), ensure_ascii=False),
                        "is_manual_sql": bool(record.get("is_manual_sql", False)),
                    },
                )
            conn.commit()

    def list_history(self, limit: int = 30) -> list[dict[str, Any]]:
        self.ensure_open()
        assert self.audit_pool is not None
        with self.audit_pool.connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT
                        id, question, status, safe_sql, reflexion_rounds,
                        row_count, execution_ms, total_ms, is_manual_sql, is_pinned,
                        chart_config->>'chart_type' AS chart_type,
                        created_at
                    FROM audit.query_history
                    ORDER BY is_pinned DESC, created_at DESC
                    LIMIT %s;
                    """,
                    (limit,),
                )
                return list(cur.fetchall())

    def get_history(self, query_id: str) -> dict[str, Any] | None:
        self.ensure_open()
        assert self.audit_pool is not None
        with self.audit_pool.connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM audit.query_history WHERE id = %s;",
                    (query_id,),
                )
                return cur.fetchone()

    def toggle_pin(self, query_id: str) -> bool | None:
        self.ensure_open()
        assert self.audit_pool is not None
        with self.audit_pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE audit.query_history
                    SET is_pinned = NOT is_pinned
                    WHERE id = %s
                    RETURNING is_pinned;
                    """,
                    (query_id,),
                )
                row = cur.fetchone()
            conn.commit()
            return bool(row[0]) if row else None

    def delete_history(self, query_id: str) -> bool:
        self.ensure_open()
        assert self.audit_pool is not None
        with self.audit_pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM audit.query_history WHERE id = %s;", (query_id,))
                deleted = cur.rowcount > 0
            conn.commit()
            return deleted

    def update_attribution(self, query_id: str, attribution: dict[str, Any]) -> None:
        self.ensure_open()
        assert self.audit_pool is not None
        with self.audit_pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE audit.query_history SET attribution = %s::jsonb WHERE id = %s;",
                    (json.dumps(attribution, ensure_ascii=False), query_id),
                )
            conn.commit()


db_manager = DatabaseManager()
