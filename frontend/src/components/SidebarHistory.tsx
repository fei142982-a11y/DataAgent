import { useState } from "react";
import { ChevronDown, ChevronRight, Database, History, Pin, Trash2 } from "lucide-react";
import type { HistorySummary, SchemaTable } from "../types";

interface Props {
  history: HistorySummary[];
  selectedId: string | null;
  tables: SchemaTable[];
  onSelectHistory: (id: string) => void;
  onTogglePin: (id: string) => void;
  onDeleteHistory: (id: string) => void;
}

export function SidebarHistory({
  history,
  selectedId,
  tables,
  onSelectHistory,
  onTogglePin,
  onDeleteHistory,
}: Props) {
  const [tab, setTab] = useState<"history" | "schema">("history");
  const [openTable, setOpenTable] = useState<string>("orders");

  return (
    <aside className="sidebar">
      <div className="sidebar-tabs">
        <button
          className={`sidebar-tab ${tab === "history" ? "active" : ""}`}
          onClick={() => setTab("history")}
        >
          <History size={15} />
          历史审计 ({history.length})
        </button>
        <button
          className={`sidebar-tab ${tab === "schema" ? "active" : ""}`}
          onClick={() => setTab("schema")}
        >
          <Database size={15} />
          业务表 ({tables.length})
        </button>
      </div>

      <div className="sidebar-scroll">
        {tab === "history" ? (
          history.length === 0 ? (
            <div style={{ padding: "24px 12px", textAlign: "center", color: "#64748b", fontSize: 12.5 }}>
              暂无查询审计记录，点击右侧示例问题即可体验。
            </div>
          ) : (
            history.map((item) => {
              const statusColor =
                item.status === "success" ? "#0f766e" : item.status === "blocked" ? "#b91c1c" : "#b45309";
              const statusLabel =
                item.status === "success" ? "成功" : item.status === "blocked" ? "已拦截" : "失败";

              return (
                <div
                  key={item.id}
                  className={`history-item ${selectedId === item.id ? "selected" : ""}`}
                  onClick={() => onSelectHistory(item.id)}
                >
                  <div className="history-q">{item.question}</div>
                  <div className="history-meta">
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <span style={{ color: statusColor, fontWeight: 700 }}>● {statusLabel}</span>
                      {item.is_manual_sql && <span className="tag-badge">手动SQL</span>}
                      {item.reflexion_rounds > 0 && (
                        <span className="tag-badge amber">自愈 {item.reflexion_rounds} 轮</span>
                      )}
                      {item.status === "success" && <span>{item.row_count} 行</span>}
                    </div>
                    <div className="history-actions" onClick={(e) => e.stopPropagation()}>
                      <button
                        className="icon-btn"
                        title={item.is_pinned ? "取消置顶" : "置顶"}
                        onClick={() => onTogglePin(item.id)}
                        style={{ color: item.is_pinned ? "#1d4ed8" : undefined }}
                      >
                        <Pin size={13} />
                      </button>
                      <button
                        className="icon-btn"
                        title="删除记录"
                        onClick={() => onDeleteHistory(item.id)}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })
          )
        ) : (
          tables.map((t) => {
            const isOpen = openTable === t.name;
            return (
              <div key={t.name} className="schema-table-card">
                <button
                  className="schema-table-head"
                  onClick={() => setOpenTable(isOpen ? "" : t.name)}
                >
                  <span>
                    <span className="mono" style={{ color: "#1d4ed8" }}>
                      {t.name}
                    </span>{" "}
                    <span style={{ fontWeight: 500, color: "#475569" }}>· {t.zh_name}</span>
                  </span>
                  {isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                </button>
                {isOpen && (
                  <div className="schema-col-list">
                    <div style={{ color: "#64748b", marginBottom: 6 }}>{t.description}</div>
                    {t.columns.map((c) => (
                      <div key={c.name} className="schema-col-row">
                        <div>
                          <span className="mono" style={{ fontWeight: 600, color: "#0f172a" }}>
                            {c.name}
                          </span>
                          <div style={{ color: "#64748b", fontSize: 11 }}>{c.comment}</div>
                        </div>
                        <span className="mono" style={{ color: "#0f766e", fontSize: 10.5, flexShrink: 0 }}>
                          {c.type}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}
