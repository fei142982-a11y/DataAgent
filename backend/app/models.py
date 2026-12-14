from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=500, description="自然语言查数问题")
    enable_pruning: bool = Field(default=True, description="是否启用动态 Schema 剪枝")
    enable_fewshot: bool = Field(default=True, description="是否注入动态召回的 Few-Shot 范例")
    enable_reflexion: bool = Field(default=True, description="是否启用 Reflexion 错误自愈")
    max_reflexion_rounds: int | None = Field(default=None, ge=0, le=5)
    include_attribution: bool = Field(default=True, description="是否在查数后自动生成业务归因结论")


class ManualSqlRequest(BaseModel):
    sql: str = Field(..., min_length=6, max_length=8000, description="待安全校验并执行的 SQL")
    question: str = Field(default="手动 SQL 查询", max_length=500)
    include_attribution: bool = Field(default=False)


class ColumnSchema(BaseModel):
    name: str
    data_type: Literal["string", "number", "date", "boolean", "unknown"]


class ChartSeries(BaseModel):
    name: str
    field: str
    type: Literal["line", "bar", "pie"]


class ChartRecommendation(BaseModel):
    chart_type: Literal["line", "bar", "pie", "table", "kpi"]
    title: str
    subtitle: str = ""
    x_field: str | None = None
    y_fields: list[str] = Field(default_factory=list)
    series: list[ChartSeries] = Field(default_factory=list)
    reason: str = ""
    echarts_option: dict[str, Any] = Field(default_factory=dict)


class AttributionResult(BaseModel):
    summary: str
    key_findings: list[str] = Field(default_factory=list)
    anomalies: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)


class TraceStep(BaseModel):
    step: str
    title: str
    status: Literal["ok", "warning", "error", "retrying"]
    duration_ms: float = 0.0
    detail: dict[str, Any] = Field(default_factory=dict)


class GuardCheckResult(BaseModel):
    allowed: bool
    safe_sql: str = ""
    reason: str = ""
    rewritten_limit: bool = False
    tables_referenced: list[str] = Field(default_factory=list)
    checks_passed: list[str] = Field(default_factory=list)


class QueryResponse(BaseModel):
    query_id: str
    question: str
    status: Literal["success", "blocked", "error"]
    pruned_tables: list[str] = Field(default_factory=list)
    generated_sql: str = ""
    safe_sql: str = ""
    columns: list[ColumnSchema] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    reflexion_rounds: int = 0
    execution_ms: float = 0.0
    total_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    chart: ChartRecommendation | None = None
    attribution: AttributionResult | None = None
    trace: list[TraceStep] = Field(default_factory=list)
    error_message: str | None = None
    is_manual_sql: bool = False
    created_at: datetime | None = None


class HistorySummary(BaseModel):
    id: str
    question: str
    status: str
    safe_sql: str
    reflexion_rounds: int
    row_count: int
    execution_ms: float
    total_ms: float
    is_manual_sql: bool
    is_pinned: bool
    chart_type: str | None = None
    created_at: datetime
