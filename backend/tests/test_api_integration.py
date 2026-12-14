from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health_and_schema_endpoints() -> None:
    with TestClient(app) as client:
        h = client.get("/api/health").json()
        assert h["database"]["postgres"] == "ok"
        assert h["database"]["readonly_user"] == "dataagent_ro"
        assert h["database"]["orders_count"] > 5000

        sc = client.get("/api/schema").json()
        assert len(sc["tables"]) == 8
        assert len(sc["suggested_questions"]) >= 6


def test_manual_sql_chart_history_csv_and_ast_blocking() -> None:
    with TestClient(app) as client:
        # 1) 合法时间序列查询 -> 自动推荐折线图 + 落审计表 + 导出 UTF-8 BOM CSV
        sql = """
        SELECT TO_CHAR(DATE_TRUNC('month', created_at), 'YYYY-MM') AS month,
               COUNT(*) AS valid_orders,
               ROUND(SUM(total_amount), 2) AS net_gmv
        FROM orders
        WHERE order_status IN ('completed', 'paid')
        GROUP BY 1
        ORDER BY 1
        """
        res = client.post(
            "/api/sql/execute",
            json={"sql": sql, "question": "集成测试：近一年月度净营收趋势"},
        ).json()
        assert res["status"] == "success"
        assert res["row_count"] == 12
        assert res["chart"]["chart_type"] == "line"
        qid = res["query_id"]

        # 2) Writable CTE 恶意删表 -> 必须被 AST 安全网关硬拦截
        bad = client.post(
            "/api/sql/execute",
            json={
                "sql": "WITH x AS (DELETE FROM orders RETURNING *) SELECT * FROM x",
                "question": "集成测试：Writable CTE 拦截",
            },
        ).json()
        assert bad["status"] == "blocked"
        bad_id = bad["query_id"]

        # 3) 审计历史回放、置顶与 UTF-8 BOM CSV 导出
        replay = client.get(f"/api/history/{qid}").json()
        assert replay["row_count"] == 12
        pin = client.post(f"/api/history/{qid}/pin").json()
        assert pin["is_pinned"] is True

        csv_resp = client.get(f"/api/history/{qid}/csv")
        assert csv_resp.status_code == 200
        assert csv_resp.content.startswith(b"\xef\xbb\xbf")
        assert b"month,valid_orders,net_gmv" in csv_resp.content

        # 4) 清理测试产生的审计记录
        assert client.delete(f"/api/history/{qid}").json()["deleted"] is True
        assert client.delete(f"/api/history/{bad_id}").json()["deleted"] is True


def test_reflexion_self_healing_and_schema_widening() -> None:
    """验证 Reflexion 在遭遇真实 PostgreSQL 报错时能回传报错上下文、自动放宽全量 Schema 并完成自愈。"""
    from app.agent.llm_client import LLMJsonResult
    from app.agent.orchestrator import DataAgentOrchestrator
    from app.db import db_manager
    from app.models import QueryRequest

    class FakeHealingLLM:
        is_configured = True

        def __init__(self) -> None:
            self.calls: list[list[dict[str, str]]] = []

        def chat_json(self, messages, temperature=None, max_tokens=1400):
            self.calls.append(messages)
            if len(self.calls) == 1:
                # 第 1 轮故意写错字段名，触发真实 PostgreSQL column does not exist 报错
                return LLMJsonResult(
                    data={
                        "thought": "初次尝试",
                        "sql": "SELECT nonexistent_col, COUNT(*) FROM orders GROUP BY 1",
                        "chart_hint": "bar",
                        "title": "测试",
                    },
                    raw_text="{}",
                    prompt_tokens=120,
                    completion_tokens=40,
                    duration_ms=12.0,
                    model="fake-llm",
                )
            # 第 2 轮检查是否收到了精确报错上下文，再输出正确 SQL
            user_prompt = messages[-1]["content"]
            assert "does not exist" in user_prompt
            return LLMJsonResult(
                data={
                    "thought": "根据 PostgreSQL 报错修正字段为 order_status",
                    "sql": "SELECT order_status, COUNT(*) AS cnt FROM orders GROUP BY order_status ORDER BY cnt DESC",
                    "chart_hint": "bar",
                    "title": "订单状态分布",
                },
                raw_text="{}",
                prompt_tokens=180,
                completion_tokens=45,
                duration_ms=15.0,
                model="fake-llm",
            )

    db_manager.open()
    fake_llm = FakeHealingLLM()
    orch = DataAgentOrchestrator(db=db_manager, llm=fake_llm)  # type: ignore[arg-type]
    resp = orch.run_natural_query(
        QueryRequest(
            question="按订单状态统计订单量",
            enable_pruning=True,
            enable_reflexion=True,
            include_attribution=False,
        ),
        save_audit=False,
    )
    assert resp.status == "success"
    assert resp.reflexion_rounds == 1
    assert len(resp.pruned_tables) == 8  # 遭遇 does not exist 自动触发全量 Schema 放宽兜底
    assert resp.row_count == 4
    assert len(fake_llm.calls) == 2

