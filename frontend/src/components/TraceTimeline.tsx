import { useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, RefreshCw, ShieldAlert } from "lucide-react";
import type { TraceStep } from "../types";

interface Props {
  steps: TraceStep[];
  loading: boolean;
  totalMs?: number;
  promptTokens?: number;
  completionTokens?: number;
}

export function TraceTimeline({ steps, loading, totalMs, promptTokens, completionTokens }: Props) {
  const [expanded, setExpanded] = useState(true);

  if (steps.length === 0 && !loading) return null;

  return (
    <div className="card">
      <div className="card-header" style={{ marginBottom: expanded ? 12 : 0 }}>
        <div className="card-title">
          <Activity size={16} color="#1d4ed8" />
          Agent 执行与 Reflexion 轨迹
          {loading && <span className="tag-badge blue">流式执行中...</span>}
          {!loading && totalMs !== undefined && totalMs > 0 && (
            <span className="tag-badge">{Math.round(totalMs)} ms</span>
          )}
          {!loading && (promptTokens || 0) + (completionTokens || 0) > 0 && (
            <span className="tag-badge teal">
              {(promptTokens || 0) + (completionTokens || 0)} tokens
            </span>
          )}
        </div>
        <button className="btn btn-sm" onClick={() => setExpanded((v) => !v)}>
          {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          {expanded ? "收起轨迹" : "展开轨迹"}
        </button>
      </div>

      {expanded && (
        <div className="trace-list">
          {steps.map((s, idx) => {
            const detail = s.detail || {};
            const selectedTables = Array.isArray(detail.selected_tables)
              ? (detail.selected_tables as string[])
              : [];
            const bridgeTables = Array.isArray(detail.bridge_tables)
              ? (detail.bridge_tables as string[])
              : [];
            const fewShots = Array.isArray(detail.few_shot_ids)
              ? (detail.few_shot_ids as string[])
              : [];
            const checks = Array.isArray(detail.checks_passed)
              ? (detail.checks_passed as string[])
              : [];

            return (
              <div key={`${s.step}-${idx}`} className={`trace-item ${s.status}`}>
                <div className="trace-head">
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    {s.status === "ok" && <CheckCircle2 size={15} color="#0f766e" />}
                    {s.status === "retrying" && <RefreshCw size={15} color="#b45309" />}
                    {s.status === "error" && <ShieldAlert size={15} color="#b91c1c" />}
                    {s.status === "warning" && <AlertTriangle size={15} color="#b45309" />}
                    <span>{s.title}</span>
                  </div>
                  <span className="mono" style={{ color: "#64748b", fontSize: 11 }}>
                    {s.duration_ms > 0 ? `${s.duration_ms.toFixed(1)} ms` : ""}
                  </span>
                </div>

                <div className="trace-detail">
                  {selectedTables.length > 0 && (
                    <>
                      <span>选中表：</span>
                      {selectedTables.map((t) => (
                        <span key={t} className="tag-badge blue">
                          {t}
                        </span>
                      ))}
                    </>
                  )}
                  {bridgeTables.length > 0 && (
                    <>
                      <span>FK 桥接补全：</span>
                      {bridgeTables.map((t) => (
                        <span key={t} className="tag-badge teal">
                          +{t}
                        </span>
                      ))}
                    </>
                  )}
                  {fewShots.length > 0 && (
                    <span className="tag-badge">Few-Shot ×{fewShots.length}</span>
                  )}
                  {typeof detail.thought === "string" && detail.thought && (
                    <div style={{ width: "100%", color: "#334155" }}>思路：{detail.thought}</div>
                  )}
                  {checks.length > 0 && (
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 5, width: "100%" }}>
                      {checks.map((c) => (
                        <span key={c} className="tag-badge teal">
                          ✓ {c}
                        </span>
                      ))}
                    </div>
                  )}
                  {typeof detail.row_count === "number" && (
                    <span className="tag-badge">
                      返回 {detail.row_count} 行{detail.truncated ? "（已触发上限截断）" : ""}
                    </span>
                  )}
                  {typeof detail.reason === "string" && detail.reason && (
                    <div style={{ width: "100%" }}>{detail.reason}</div>
                  )}
                  {typeof detail.error === "string" && detail.error && (
                    <div style={{ width: "100%", color: "#991b1b" }} className="mono">
                      {detail.error}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
