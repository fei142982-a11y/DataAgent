import { AlertTriangle, Sparkles, ArrowRight } from "lucide-react";
import type { AttributionResult } from "../types";

interface Props {
  attribution?: AttributionResult | null;
  loading: boolean;
  canRun: boolean;
  onTrigger: () => void;
  onFollowUp: (q: string) => void;
}

export function AttributionCard({ attribution, loading, canRun, onTrigger, onFollowUp }: Props) {
  if (!attribution && !canRun) return null;

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <Sparkles size={16} color="#0f766e" />
          业务结论与异常波动归因
        </div>
        {canRun && (
          <button className="btn btn-sm" disabled={loading} onClick={onTrigger}>
            <Sparkles size={13} />
            {loading ? "归因分析中..." : attribution ? "重新归因" : "一键深度归因"}
          </button>
        )}
      </div>

      {!attribution ? (
        <div style={{ fontSize: 13, color: "#64748b" }}>
          点击右上角「一键深度归因」，让 Agent 基于当前真实查数结果提炼核心结论与异常点。
        </div>
      ) : (
        <div className="attr-grid">
          <div className="attr-summary">{attribution.summary}</div>

          {attribution.key_findings.length > 0 && (
            <ul className="attr-list">
              {attribution.key_findings.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          )}

          {attribution.anomalies.length > 0 && (
            <div className="anomaly-box">
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, marginBottom: 4 }}>
                <AlertTriangle size={14} /> 检测到异常波动信号
              </div>
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {attribution.anomalies.map((a, idx) => (
                  <li key={idx}>{a}</li>
                ))}
              </ul>
            </div>
          )}

          {attribution.follow_up_questions.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 2 }}>
              {attribution.follow_up_questions.map((fq, idx) => (
                <button
                  key={idx}
                  className="prompt-chip"
                  onClick={() => onFollowUp(fq)}
                >
                  <ArrowRight size={12} color="#1d4ed8" />
                  {fq}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
