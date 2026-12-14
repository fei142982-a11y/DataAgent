"""
基于 sqlglot AST 的 PostgreSQL 只读 SQL 安全网关（纵深防御核心模块）。

5 层拦截与改写机制：
  1. 单语句强制约束：禁止通过分号堆叠多条语句。
  2. 顶层与全树 AST 只读白名单：只允许 SELECT / SetOperation(UNION/INTERSECT/EXCEPT)，
     并递归扫描整棵 AST（包括 CTE 与子查询），封死 PostgreSQL Writable CTE
     （如 WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d）与 SELECT INTO 写表绕过。
  3. 危险函数黑名单：阻断 pg_sleep、文件读写、dblink、会话终止、配置读写等提权/DoS 函数。
  4. Schema 与表级白名单：仅允许访问 analytics 下的 8 张业务表（阻断 pg_catalog/audit/系统表与幻觉表名）。
  5. AST 级安全 LIMIT 注入与封顶：无 LIMIT 自动补齐 LIMIT N，超限 LIMIT 自动钳位，
     并由 AST 规范化重新生成纯净 SQL。
"""

from __future__ import annotations

import re
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from app.models import GuardCheckResult

ALLOWED_SCHEMA = "analytics"
ALLOWED_TABLES = frozenset(
    {
        "regions",
        "users",
        "categories",
        "products",
        "campaigns",
        "orders",
        "order_items",
        "refunds",
    }
)

FORBIDDEN_SCHEMAS = frozenset(
    {
        "pg_catalog",
        "information_schema",
        "pg_toast",
        "pg_temp",
        "audit",
        "public",
    }
)

DANGEROUS_FUNCTIONS = frozenset(
    {
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_rotate_logfile",
        "pg_switch_wal",
        "pg_export_snapshot",
        "dblink",
        "dblink_exec",
        "dblink_connect",
        "dblink_send_query",
        "lo_import",
        "lo_export",
        "lo_unlink",
        "lo_from_bytea",
        "query_to_xml",
        "query_to_xml_and_xmlschema",
        "table_to_xml",
        "database_to_xml",
        "set_config",
        "current_setting",
        "inet_server_addr",
        "inet_client_addr",
    }
)

# 动态收集当前 sqlglot 版本存在的写/管理类 AST 节点类型，避免跨版本 AttributeError
_FORBIDDEN_NODE_NAMES = (
    "Insert",
    "Update",
    "Delete",
    "Drop",
    "Alter",
    "Create",
    "TruncateTable",
    "Merge",
    "Command",
    "Copy",
    "Transaction",
    "Commit",
    "Rollback",
    "Set",
    "Grant",
    "Revoke",
    "Use",
    "Lock",
    "Into",
    "Pragma",
    "Attach",
    "Detach",
    "Analyze",
    "Vacuum",
    "Refresh",
)
FORBIDDEN_EXPR_TYPES: tuple[type[exp.Expression], ...] = tuple(
    cls for name in _FORBIDDEN_NODE_NAMES if (cls := getattr(exp, name, None)) is not None
)

# 防御性兜底关键字匹配（针对 sqlglot 可能回退为 Command 或特殊语法的极端 PostgreSQL 语句）
_RAW_FORBIDDEN_PREFIX = re.compile(
    r"^\s*(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|COPY|CALL|DO|EXECUTE|PREPARE|LOCK|VACUUM|REINDEX|CLUSTER|BEGIN|COMMIT|ROLLBACK|SET|RESET|SHOW|EXPLAIN)\b",
    re.IGNORECASE,
)


def strip_markdown_fences(sql: str) -> str:
    text = (sql or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _extract_limit_value(limit_expr: exp.Limit | None) -> int | None:
    if limit_expr is None:
        return None
    val_node = limit_expr.expression
    if isinstance(val_node, exp.Literal) and val_node.is_int:
        try:
            return int(val_node.this)
        except (TypeError, ValueError):
            return None
    return None


def validate_and_rewrite_sql(raw_sql: str, max_rows: int = 500) -> GuardCheckResult:
    cleaned = strip_markdown_fences(raw_sql)
    if not cleaned:
        return GuardCheckResult(allowed=False, reason="SQL 语句为空。")

    if _RAW_FORBIDDEN_PREFIX.match(cleaned):
        return GuardCheckResult(
            allowed=False,
            reason="检测到非只读或受限 SQL 开头指令，安全网关仅允许 SELECT / WITH 只读查询。",
        )

    # 1. 解析 AST（PostgreSQL 方言）并校验严格单语句
    try:
        statements = [stmt for stmt in sqlglot.parse(cleaned, read="postgres") if stmt is not None]
    except ParseError as exc:
        return GuardCheckResult(allowed=False, reason=f"SQL 语法解析失败：{exc}")

    if len(statements) == 0:
        return GuardCheckResult(allowed=False, reason="未解析到有效 SQL 语句。")
    if len(statements) > 1:
        return GuardCheckResult(
            allowed=False,
            reason=f"检测到 {len(statements)} 条堆叠语句，安全网关严格禁止多语句执行。",
        )

    ast = statements[0]
    checks_passed = ["单语句 AST 解析通过"]

    # 2. 顶层必须是 SELECT 或集合查询（UNION / INTERSECT / EXCEPT）
    if not isinstance(ast, (exp.Select, exp.SetOperation)):
        return GuardCheckResult(
            allowed=False,
            reason=f"不允许的顶层语句类型：{type(ast).__name__}，仅允许只读 SELECT 查询。",
        )

    # 3. 递归全树扫描，封死 Writable CTE / SELECT INTO / 子查询写操作
    for node in ast.walk():
        if isinstance(node, FORBIDDEN_EXPR_TYPES):
            return GuardCheckResult(
                allowed=False,
                reason=f"AST 深层节点检测到受限写/管理操作（{type(node).__name__}），已拦截。",
            )
    checks_passed.append("全树只读白名单校验通过（含 Writable CTE / SELECT INTO 防护）")

    # 4. 危险函数黑名单检查
    for fn in ast.find_all((exp.Func, exp.Anonymous)):
        names = {
            (fn.sql_name() or "").lower(),
            (getattr(fn, "name", "") or "").lower(),
        }
        hit = names & DANGEROUS_FUNCTIONS
        if hit:
            return GuardCheckResult(
                allowed=False,
                reason=f"检测到受限危险函数：{', '.join(sorted(hit))}，已拦截。",
            )
    checks_passed.append("危险系统函数黑名单校验通过")

    # 5. Schema 与业务表白名单检查（排除 CTE 临时别名）
    cte_names: set[str] = set()
    for cte in ast.find_all(exp.CTE):
        alias = (cte.alias_or_name or "").lower()
        if alias:
            cte_names.add(alias)

    referenced_tables: list[str] = []
    for tbl in ast.find_all(exp.Table):
        catalog = (tbl.catalog or "").lower()
        schema = (tbl.db or "").lower()
        name = (tbl.name or "").lower()

        if catalog:
            return GuardCheckResult(
                allowed=False,
                reason=f"禁止跨数据库引用：{tbl.sql(dialect='postgres')}。",
            )
        if schema:
            if schema in FORBIDDEN_SCHEMAS or schema != ALLOWED_SCHEMA:
                return GuardCheckResult(
                    allowed=False,
                    reason=f"禁止访问非业务 Schema「{schema}」，仅允许访问 {ALLOWED_SCHEMA}。",
                )
        if not name:
            continue
        if not schema and name in cte_names:
            continue
        if name not in ALLOWED_TABLES:
            return GuardCheckResult(
                allowed=False,
                reason=f"表「{name}」不在允许的业务表白名单内（允许表：{', '.join(sorted(ALLOWED_TABLES))}）。",
            )
        if name not in referenced_tables:
            referenced_tables.append(name)

    checks_passed.append("业务表与 Schema 白名单校验通过")

    # 6. AST 级别 LIMIT 注入与封顶
    rewritten_limit = False
    existing_limit = ast.args.get("limit")
    if existing_limit is None:
        ast = ast.limit(max_rows)
        rewritten_limit = True
    else:
        limit_val = _extract_limit_value(existing_limit)
        if limit_val is None or limit_val <= 0 or limit_val > max_rows:
            ast = ast.limit(max_rows)
            rewritten_limit = True

    checks_passed.append(
        f"行上限保护已生效（{'自动注入/钳位' if rewritten_limit else '原查询满足'} <= {max_rows} 行）"
    )

    safe_sql = ast.sql(dialect="postgres", pretty=True)
    return GuardCheckResult(
        allowed=True,
        safe_sql=safe_sql,
        rewritten_limit=rewritten_limit,
        tables_referenced=referenced_tables,
        checks_passed=checks_passed,
    )
