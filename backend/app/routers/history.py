from __future__ import annotations

import csv
import io
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.agent.chart_recommender import infer_column_schemas, recommend_chart
from app.db import db_manager
from app.models import AttributionResult, ChartRecommendation, HistorySummary, QueryResponse, TraceStep

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("", response_model=list[HistorySummary])
def list_history(limit: int = 30) -> list[HistorySummary]:
    items = db_manager.list_history(limit=min(max(limit, 1), 100))
    return [HistorySummary(**item) for item in items]


@router.get("/{query_id}", response_model=QueryResponse)
def replay_history(query_id: str) -> QueryResponse:
    """回放历史审计记录，并实时从只读库重新执行安全 SQL 获取最新结果集与图表。"""
    rec = db_manager.get_history(query_id)
    if not rec:
        raise HTTPException(status_code=404, detail="历史记录不存在。")

    columns = []
    rows = []
    truncated = False
    exec_ms = float(rec.get("execution_ms") or 0.0)
    safe_sql = rec.get("safe_sql") or ""

    if rec.get("status") == "success" and safe_sql:
        col_names, rows, exec_ms, truncated = db_manager.execute_readonly_query(safe_sql)
        columns = infer_column_schemas(col_names, rows)

    chart = None
    if rec.get("chart_config"):
        try:
            chart = ChartRecommendation(**rec["chart_config"])
        except Exception:
            chart = recommend_chart(rec["question"], columns, rows) if rows else None
    elif rows:
        chart = recommend_chart(rec["question"], columns, rows)

    attribution = None
    if rec.get("attribution"):
        try:
            attribution = AttributionResult(**rec["attribution"])
        except Exception:
            attribution = None

    trace = []
    for t in rec.get("trace_steps") or []:
        try:
            trace.append(TraceStep(**t))
        except Exception:
            pass

    return QueryResponse(
        query_id=rec["id"],
        question=rec["question"],
        status=rec["status"],
        pruned_tables=rec.get("pruned_tables") or [],
        generated_sql=rec.get("generated_sql") or "",
        safe_sql=safe_sql,
        columns=columns,
        rows=rows,
        row_count=len(rows) if rows else int(rec.get("row_count") or 0),
        truncated=truncated,
        reflexion_rounds=int(rec.get("reflexion_rounds") or 0),
        execution_ms=exec_ms,
        total_ms=float(rec.get("total_ms") or 0.0),
        prompt_tokens=int(rec.get("prompt_tokens") or 0),
        completion_tokens=int(rec.get("completion_tokens") or 0),
        chart=chart,
        attribution=attribution,
        trace=trace,
        error_message=rec.get("error_message"),
        is_manual_sql=bool(rec.get("is_manual_sql", False)),
        created_at=rec.get("created_at"),
    )


@router.post("/{query_id}/pin")
def toggle_pin(query_id: str) -> dict:
    pinned = db_manager.toggle_pin(query_id)
    if pinned is None:
        raise HTTPException(status_code=404, detail="历史记录不存在。")
    return {"id": query_id, "is_pinned": pinned}


@router.delete("/{query_id}")
def delete_history(query_id: str) -> dict:
    ok = db_manager.delete_history(query_id)
    if not ok:
        raise HTTPException(status_code=404, detail="历史记录不存在。")
    return {"deleted": True, "id": query_id}


@router.get("/{query_id}/csv")
def export_csv(query_id: str) -> StreamingResponse:
    """导出带 UTF-8 BOM 的 CSV 文件，确保 Windows Excel 直接双击打开无中文乱码。"""
    rec = db_manager.get_history(query_id)
    if not rec or rec.get("status") != "success" or not rec.get("safe_sql"):
        raise HTTPException(status_code=404, detail="无可导出的成功查询记录。")

    col_names, rows, _, _ = db_manager.execute_readonly_query(rec["safe_sql"])
    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM
    writer = csv.DictWriter(buf, fieldnames=col_names)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)

    filename = quote(f"dataagent-{query_id[:8]}.csv")
    return StreamingResponse(
        iter([buf.getvalue().encode("utf-8")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )
