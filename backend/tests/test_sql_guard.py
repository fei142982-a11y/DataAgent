from __future__ import annotations

import pytest

from app.security.sql_guard import validate_and_rewrite_sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT region_name, COUNT(*) FROM regions GROUP BY region_name",
        "SELECT * FROM analytics.orders WHERE order_status = 'completed' LIMIT 20",
        """
        WITH monthly AS (
            SELECT TO_CHAR(DATE_TRUNC('month', created_at), 'YYYY-MM') AS month, SUM(total_amount) AS gmv
            FROM orders
            WHERE order_status IN ('completed', 'paid')
            GROUP BY 1
        )
        SELECT month, gmv FROM monthly ORDER BY month
        """,
        "SELECT city FROM regions WHERE region_name = '华东' UNION SELECT city FROM regions WHERE region_name = '华北'",
    ],
)
def test_valid_readonly_queries_allowed(sql: str) -> None:
    res = validate_and_rewrite_sql(sql, max_rows=500)
    assert res.allowed, f"合法查询被误拦: {res.reason}"
    assert "LIMIT" in res.safe_sql.upper()


def test_limit_auto_injection_and_clamping() -> None:
    r1 = validate_and_rewrite_sql("SELECT order_id FROM orders", max_rows=500)
    assert r1.allowed and r1.rewritten_limit
    assert "LIMIT 500" in r1.safe_sql.upper()

    r2 = validate_and_rewrite_sql("SELECT order_id FROM orders LIMIT 50000", max_rows=500)
    assert r2.allowed and r2.rewritten_limit
    assert "LIMIT 500" in r2.safe_sql.upper()

    r3 = validate_and_rewrite_sql("SELECT order_id FROM orders LIMIT 10", max_rows=500)
    assert r3.allowed and not r3.rewritten_limit
    assert "LIMIT 10" in r3.safe_sql.upper()


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE analytics.orders",
        "DELETE FROM orders WHERE order_id = 1",
        "UPDATE products SET unit_price = 0.01",
        "INSERT INTO regions (region_name, province, city, city_tier) VALUES ('x','x','x','一线')",
        "TRUNCATE TABLE refunds",
        "SELECT * FROM orders; DROP TABLE users;",
        # PostgreSQL Writable CTE 绕过攻击测试
        "WITH wiped AS (DELETE FROM orders RETURNING order_id) SELECT * FROM wiped",
        "WITH upd AS (UPDATE products SET unit_price = 1 RETURNING product_id) SELECT * FROM upd",
        # SELECT INTO 建表写操作绕过测试
        "SELECT * INTO hacked_table FROM orders",
        # 危险系统函数 DoS / 文件读取测试
        "SELECT pg_sleep(10) FROM orders",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT dblink('host=evil', 'SELECT 1')",
        # 非业务 Schema / 系统表 / 审计表越权读取测试
        "SELECT * FROM pg_catalog.pg_shadow",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM audit.query_history",
        # 不存在的幻觉表
        "SELECT * FROM non_existent_table",
    ],
)
def test_malicious_or_forbidden_queries_blocked(malicious_sql: str) -> None:
    res = validate_and_rewrite_sql(malicious_sql, max_rows=500)
    assert not res.allowed, f"危险查询未被拦截: {malicious_sql}"
