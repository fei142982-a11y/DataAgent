export interface ColumnSchema {
  name: string;
  data_type: "string" | "number" | "date" | "boolean" | "unknown";
}

export interface ChartSeries {
  name: string;
  field: string;
  type: "line" | "bar" | "pie";
}

export interface ChartRecommendation {
  chart_type: "line" | "bar" | "pie" | "table" | "kpi";
  title: string;
  subtitle?: string;
  x_field?: string | null;
  y_fields: string[];
  series: ChartSeries[];
  reason: string;
  echarts_option: Record<string, unknown>;
}

export interface AttributionResult {
  summary: string;
  key_findings: string[];
  anomalies: string[];
  follow_up_questions: string[];
}

export interface TraceStep {
  step: string;
  title: string;
  status: "ok" | "warning" | "error" | "retrying";
  duration_ms: number;
  detail: Record<string, unknown>;
}

export interface QueryResponse {
  query_id: string;
  question: string;
  status: "success" | "blocked" | "error";
  pruned_tables: string[];
  generated_sql: string;
  safe_sql: string;
  columns: ColumnSchema[];
  rows: Record<string, unknown>[];
  row_count: number;
  truncated: boolean;
  reflexion_rounds: number;
  execution_ms: number;
  total_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  chart?: ChartRecommendation | null;
  attribution?: AttributionResult | null;
  trace: TraceStep[];
  error_message?: string | null;
  is_manual_sql: boolean;
  created_at?: string | null;
}

export interface HistorySummary {
  id: string;
  question: string;
  status: string;
  safe_sql: string;
  reflexion_rounds: number;
  row_count: number;
  execution_ms: number;
  total_ms: number;
  is_manual_sql: boolean;
  is_pinned: boolean;
  chart_type?: string | null;
  created_at: string;
}

export interface SchemaTable {
  name: string;
  zh_name: string;
  description: string;
  columns: { name: string; type: string; comment: string }[];
  foreign_keys: { column: string; ref_table: string; ref_column: string }[];
}

export interface SuggestedQuestion {
  label: string;
  category: string;
  question: string;
}

export interface HealthInfo {
  status: string;
  llm_configured: boolean;
  llm_model: string;
  llm_base_url: string;
  database: {
    postgres: string;
    readonly_user?: string;
    audit_user?: string;
    orders_count?: number;
    history_count?: number;
    detail?: string;
  };
  guardrails: {
    sql_max_rows: number;
    statement_timeout_ms: number;
    max_reflexion_rounds: number;
  };
}
