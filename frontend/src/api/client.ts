import type {
  AttributionResult,
  HealthInfo,
  HistorySummary,
  QueryResponse,
  SchemaTable,
  SuggestedQuestion,
  TraceStep,
} from "../types";

export async function fetchHealth(): Promise<HealthInfo> {
  const res = await fetch("/api/health");
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
  return res.json();
}

export async function fetchSchema(): Promise<{
  schema: string;
  tables: SchemaTable[];
  suggested_questions: SuggestedQuestion[];
}> {
  const res = await fetch("/api/schema");
  if (!res.ok) throw new Error(`Schema load failed: ${res.status}`);
  return res.json();
}

export async function fetchHistory(limit = 30): Promise<HistorySummary[]> {
  const res = await fetch(`/api/history?limit=${limit}`);
  if (!res.ok) throw new Error(`History load failed: ${res.status}`);
  return res.json();
}

export async function replayHistory(queryId: string): Promise<QueryResponse> {
  const res = await fetch(`/api/history/${queryId}`);
  if (!res.ok) throw new Error(`History replay failed: ${res.status}`);
  return res.json();
}

export async function togglePinHistory(queryId: string): Promise<{ id: string; is_pinned: boolean }> {
  const res = await fetch(`/api/history/${queryId}/pin`, { method: "POST" });
  if (!res.ok) throw new Error("Pin failed");
  return res.json();
}

export async function deleteHistory(queryId: string): Promise<void> {
  const res = await fetch(`/api/history/${queryId}`, { method: "DELETE" });
  if (!res.ok) throw new Error("Delete failed");
}

export async function executeManualSql(
  sql: string,
  question: string,
  includeAttribution = false
): Promise<QueryResponse> {
  const res = await fetch("/api/sql/execute", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      sql,
      question,
      include_attribution: includeAttribution,
    }),
  });
  if (!res.ok) throw new Error(`SQL execute failed: ${res.status}`);
  return res.json();
}

export async function triggerAttribution(
  queryId: string
): Promise<{ query_id: string; attribution: AttributionResult; duration_ms: number; tokens: number }> {
  const res = await fetch(`/api/query/${queryId}/attribute`, { method: "POST" });
  if (!res.ok) throw new Error(`Attribution failed: ${res.status}`);
  return res.json();
}

export async function streamNaturalQuery(
  payload: {
    question: string;
    enable_pruning: boolean;
    enable_reflexion: boolean;
    include_attribution: boolean;
  },
  callbacks: {
    onStep: (step: TraceStep) => void;
    onResult: (result: QueryResponse) => void;
    onError: (msg: string) => void;
  },
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch("/api/query/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`流式请求失败（HTTP ${res.status}）`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() ?? "";

    for (const chunk of chunks) {
      const lines = chunk.split("\n");
      let eventType = "message";
      const dataLines: string[] = [];
      for (const line of lines) {
        if (line.startsWith("event:")) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) continue;
      const raw = dataLines.join("\n");
      try {
        const parsed = JSON.parse(raw);
        if (eventType === "step") {
          callbacks.onStep(parsed as TraceStep);
        } else if (eventType === "result") {
          callbacks.onResult(parsed as QueryResponse);
        } else if (eventType === "error") {
          callbacks.onError(parsed.message || "执行出错");
        }
      } catch {
        // ignore malformed heartbeat chunk
      }
    }
  }
}
