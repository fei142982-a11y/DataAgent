import { useEffect, useState } from "react";
import { Check, Code2, Copy, Play, ShieldCheck } from "lucide-react";

interface Props {
  safeSql: string;
  generatedSql: string;
  prunedTables: string[];
  executionMs: number;
  running: boolean;
  onExecuteSql: (sql: string) => void;
}

export function SqlWorkbench({
  safeSql,
  generatedSql,
  prunedTables,
  executionMs,
  running,
  onExecuteSql,
}: Props) {
  const [draft, setDraft] = useState(safeSql || generatedSql);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setDraft(safeSql || generatedSql);
  }, [safeSql, generatedSql]);

  const handleCopy = async () => {
    if (!draft) return;
    await navigator.clipboard.writeText(draft);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <Code2 size={16} color="#1d4ed8" />
          SQL 审计与手动微调执行台
          <span className="status-pill ok" style={{ padding: "2px 8px", fontSize: 11 }}>
            <ShieldCheck size={12} /> AST 只读沙箱
          </span>
          {executionMs > 0 && <span className="tag-badge">DB {executionMs.toFixed(1)} ms</span>}
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn btn-sm" onClick={handleCopy} disabled={!draft}>
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? "已复制" : "复制 SQL"}
          </button>
          <button
            className="btn btn-sm btn-primary"
            style={{ padding: "5px 12px" }}
            disabled={running || !draft.trim()}
            onClick={() => onExecuteSql(draft)}
          >
            <Play size={13} />
            安全执行并刷新图表
          </button>
        </div>
      </div>

      {prunedTables.length > 0 && (
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", marginBottom: 10, fontSize: 12, color: "#475569" }}>
          <span>涉及业务表：</span>
          {prunedTables.map((t) => (
            <span key={t} className="tag-badge blue">
              analytics.{t}
            </span>
          ))}
        </div>
      )}

      <textarea
        className="sql-editor"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        placeholder="可在此手动修改 SQL（所有手动 SQL 同样经过 AST 只读安全网关与 dataagent_ro 只读账号校验）..."
        spellCheck={false}
      />
    </div>
  );
}
