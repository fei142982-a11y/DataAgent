from __future__ import annotations

import asyncio
import json
import threading
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.agent.chart_recommender import infer_column_schemas
from app.agent.orchestrator import orchestrator
from app.db import db_manager
from app.models import ManualSqlRequest, QueryRequest, QueryResponse

router = APIRouter(prefix="/api", tags=["query"])


@router.post("/query", response_model=QueryResponse)
def run_query(req: QueryRequest) -> QueryResponse:
    return orchestrator.run_natural_query(req)


@router.post("/query/stream")
async def run_query_stream(req: QueryRequest) -> StreamingResponse:
    """SSE 流式执行接口：实时推送 Schema 剪枝、SQL 生成、AST 校验、Reflexion 自愈、图表与归因步骤。"""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, Any] | None] = asyncio.Queue()

    def on_event(event_type: str, payload: dict[str, Any]) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, (event_type, payload))

    def worker() -> None:
        try:
            orchestrator.run_natural_query(req, on_event=on_event)
        except Exception as exc:
            loop.call_soon_threadsafe(
                queue.put_nowait,
                ("error", {"message": str(exc)}),
            )
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=worker, daemon=True).start()

    async def event_generator():
        while True:
            item = await queue.get()
            if item is None:
                yield "event: done\ndata: {}\n\n"
                break
            event_name, payload = item
            yield f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/sql/execute", response_model=QueryResponse)
def execute_manual_sql(req: ManualSqlRequest) -> QueryResponse:
    return orchestrator.execute_manual_sql(
        sql=req.sql,
        question=req.question,
        include_attribution=req.include_attribution,
    )


@router.post("/query/{query_id}/attribute")
def run_attribution(query_id: str) -> dict:
    row = db_manager.get_history(query_id)
    if not row:
        raise HTTPException(status_code=404, detail="未找到对应查询记录。")
    safe_sql = row.get("safe_sql") or ""
    if not safe_sql or row.get("status") != "success":
        raise HTTPException(status_code=400, detail="仅成功执行的查询支持业务归因分析。")

    col_names, data_rows, _, _ = db_manager.execute_readonly_query(safe_sql)
    col_schemas = infer_column_schemas(col_names, data_rows)
    attr, p_tok, c_tok, attr_ms = orchestrator.generate_attribution(
        question=row["question"],
        safe_sql=safe_sql,
        columns=col_schemas,
        rows=data_rows,
    )
    db_manager.update_attribution(query_id, attr.model_dump())
    return {
        "query_id": query_id,
        "attribution": attr.model_dump(),
        "duration_ms": attr_ms,
        "tokens": p_tok + c_tok,
    }
