import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Database,
  Play,
  RefreshCw,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Square,
} from "lucide-react";
import {
  deleteHistory,
  executeManualSql,
  fetchHealth,
  fetchHistory,
  fetchSchema,
  replayHistory,
  streamNaturalQuery,
  togglePinHistory,
  triggerAttribution,
} from "./api/client";
import type {
  HealthInfo,
  HistorySummary,
  QueryResponse,
  SchemaTable,
  SuggestedQuestion,
  TraceStep,
} from "./types";
import { SidebarHistory } from "./components/SidebarHistory";
import { TraceTimeline } from "./components/TraceTimeline";
import { ChartCanvas } from "./components/ChartCanvas";
import { SqlWorkbench } from "./components/SqlWorkbench";
import { AttributionCard } from "./components/AttributionCard";

export function App() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [tables, setTables] = useState<SchemaTable[]>([]);
  const [suggestions, setSuggestions] = useState<SuggestedQuestion[]>([]);
  const [history, setHistory] = useState<HistorySummary[]>([]);

  const [question, setQuestion] = useState("");
  const [enablePruning, setEnablePruning] = useState(true);
  const [enableReflexion, setEnableReflexion] = useState(true);
  const [includeAttribution, setIncludeAttribution] = useState(true);

  const [loading, setLoading] = useState(false);
  const [attrLoading, setAttrLoading] = useState(false);
  const [liveTrace, setLiveTrace] = useState<TraceStep[]>([]);
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadBootstrap = async () => {
    try {
      const [h, sc, hist] = await Promise.all([fetchHealth(), fetchSchema(), fetchHistory()]);
      setHealth(h);
      setTables(sc.tables);
      setSuggestions(sc.suggested_questions);
      setHistory(hist);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "后端服务连接失败，请确认 FastAPI 已启动。");
    }
  };

  useEffect(() => {
    void loadBootstrap();
  }, []);

  const refreshHistory = async () => {
    try {
      const hist = await fetchHistory();
      setHistory(hist);
    } catch {
      // ignore transient refresh failure
    }
  };

  const handleRunQuestion = async (overrideQ?: string) => {
    const q = (overrideQ ?? question).trim();
    if (!q || loading) return;
    if (overrideQ !== undefined) setQuestion(overrideQ);

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setErrorBanner(null);
    setLiveTrace([]);
    setResult(null);

    try {
      await streamNaturalQuery(
        {
          question: q,
          enable_pruning: enablePruning,
          enable_reflexion: enableReflexion,
          include_attribution: includeAttribution,
        },
        {
          onStep: (step) => setLiveTrace((prev) => [...prev, step]),
          onResult: (res) => {
            setResult(res);
            setLiveTrace(res.trace || []);
          },
          onError: (msg) => setErrorBanner(msg),
        },
        controller.signal
      );
      await refreshHistory();
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setErrorBanner(err instanceof Error ? err.message : "查询执行异常");
      }
    } finally {
      setLoading(false);
      abortRef.current = null;
    }
  };

  const handleAbort = () => {
    abortRef.current?.abort();
    setLoading(false);
  };

  const handleManualSql = async (sql: string) => {
    if (!sql.trim() || loading) return;
    setLoading(true);
    setErrorBanner(null);
    try {
      const res = await executeManualSql(sql, result?.question || question || "手动微调 SQL 查询");
      setResult(res);
      setLiveTrace(res.trace || []);
      await refreshHistory();
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "手动 SQL 执行失败");
    } finally {
      setLoading(false);
    }
  };

  const handleSelectHistory = async (id: string) => {
    setLoading(true);
    setErrorBanner(null);
    try {
      const res = await replayHistory(id);
      setQuestion(res.question);
      setResult(res);
      setLiveTrace(res.trace || []);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "历史记录回放失败");
    } finally {
      setLoading(false);
    }
  };

  const handleTriggerAttr = async () => {
    if (!result?.query_id || attrLoading) return;
    setAttrLoading(true);
    try {
      const res = await triggerAttribution(result.query_id);
      setResult((prev) => (prev ? { ...prev, attribution: res.attribution } : prev));
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "业务归因分析失败");
    } finally {
      setAttrLoading(false);
    }
  };

  const dbOk = health?.database?.postgres === "ok";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-logo">DA</div>
          <div>
            <div className="brand-title">DataAgent</div>
            <div className="brand-sub">Text-to-SQL · AST 只读安全网关 · Reflexion 错误自愈 BI 工作台</div>
          </div>
        </div>

        <div className="topbar-meta">
          <span className={`status-pill ${dbOk ? "ok" : "err"}`}>
            <Database size={13} />
            {dbOk
              ? `PG 只读沙箱 (${health?.database.readonly_user}) · ${health?.database.orders_count} 订单`
              : "PostgreSQL 未连接"}
          </span>

          <span className={`status-pill ${health?.llm_configured ? "ok" : "warn"}`}>
            <Sparkles size={13} />
            {health?.llm_configured ? `LLM: ${health.llm_model}` : "待配置 LLM_API_KEY"}
          </span>

          <button
            className={`toggle-chip ${enablePruning ? "active" : ""}`}
            onClick={() => setEnablePruning((v) => !v)}
            title="开启后按问题动态剪枝无关业务表并自动用外键图补全桥接表"
          >
            <SlidersHorizontal size={12} /> Schema 剪枝: {enablePruning ? "开" : "关"}
          </button>

          <button
            className={`toggle-chip ${enableReflexion ? "active" : ""}`}
            onClick={() => setEnableReflexion((v) => !v)}
            title="开启后遇到语法或执行报错自动回传错误上下文修正（最多 3 轮）"
          >
            <RefreshCw size={12} /> Reflexion 自愈: {enableReflexion ? "开" : "关"}
          </button>

          <button
            className={`toggle-chip ${includeAttribution ? "active" : ""}`}
            onClick={() => setIncludeAttribution((v) => !v)}
          >
            <ShieldCheck size={12} /> 自动归因: {includeAttribution ? "开" : "关"}
          </button>
        </div>
      </header>

      <div className="workspace-body">
        <SidebarHistory
          history={history}
          selectedId={result?.query_id ?? null}
          tables={tables}
          onSelectHistory={handleSelectHistory}
          onTogglePin={async (id) => {
            await togglePinHistory(id);
            await refreshHistory();
          }}
          onDeleteHistory={async (id) => {
            await deleteHistory(id);
            if (result?.query_id === id) {
              setResult(null);
              setLiveTrace([]);
            }
            await refreshHistory();
          }}
        />

        <main className="main-pane">
          {!health?.llm_configured && health && (
            <div className="banner warn">
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
              <div>
                当前尚未在 <code className="mono">backend/.env</code> 填入真实大模型 API Key，自然语言生成 SQL 将受限；
                你仍可直接点击下方「SQL 审计与手动微调执行台」或先填入 Key 重启后端解锁完整 AI 查数与 Reflexion 自愈。
              </div>
            </div>
          )}

          <section className="card">
            <div className="query-box">
              <input
                className="query-input"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleRunQuestion();
                  }
                }}
                placeholder="用自然语言提问，例如：统计近一年每月净营收、订单数和环比增长率，找出异常波动月份..."
              />
              {loading ? (
                <button className="btn" onClick={handleAbort}>
                  <Square size={14} /> 停止
                </button>
              ) : (
                <button
                  className="btn btn-primary"
                  disabled={!question.trim()}
                  onClick={() => void handleRunQuestion()}
                >
                  <Send size={15} /> 智能查数
                </button>
              )}
            </div>

            <div className="prompt-chips">
              {suggestions.map((s) => (
                <button
                  key={s.label}
                  className="prompt-chip"
                  onClick={() => void handleRunQuestion(s.question)}
                >
                  <span className={`chip-tag ${s.category === "安全演示" ? "danger" : ""}`}>
                    {s.category}
                  </span>
                  {s.label}
                </button>
              ))}
            </div>
          </section>

          {errorBanner && (
            <div className="banner err">
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
              <div>{errorBanner}</div>
            </div>
          )}

          {result && result.status !== "success" && (
            <div className="banner err">
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
              <div>
                <strong>{result.status === "blocked" ? "安全网关已拦截：" : "执行失败："}</strong>
                {result.error_message}
              </div>
            </div>
          )}

          <TraceTimeline
            steps={liveTrace}
            loading={loading}
            totalMs={result?.total_ms}
            promptTokens={result?.prompt_tokens}
            completionTokens={result?.completion_tokens}
          />

          {result && result.status === "success" && (
            <>
              <ChartCanvas
                queryId={result.query_id}
                chart={result.chart}
                columns={result.columns}
                rows={result.rows}
                truncated={result.truncated}
              />

              <AttributionCard
                attribution={result.attribution}
                loading={attrLoading}
                canRun={Boolean(health?.llm_configured)}
                onTrigger={handleTriggerAttr}
                onFollowUp={(fq) => void handleRunQuestion(fq)}
              />
            </>
          )}

          <SqlWorkbench
            safeSql={result?.safe_sql || ""}
            generatedSql={
              result?.generated_sql ||
              "SELECT TO_CHAR(DATE_TRUNC('month', created_at), 'YYYY-MM') AS month,\n       COUNT(*) AS valid_orders,\n       ROUND(SUM(total_amount), 2) AS net_gmv\nFROM orders\nWHERE order_status IN ('completed', 'paid')\nGROUP BY 1\nORDER BY 1;"
            }
            prunedTables={result?.pruned_tables || []}
            executionMs={result?.execution_ms || 0}
            running={loading}
            onExecuteSql={handleManualSql}
          />

          {!result && !loading && (
            <div style={{ textAlign: "center", color: "#94a3b8", fontSize: 12.5, paddingTop: 4 }}>
              <Play size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
              提示：你也可以直接点击上方 SQL 编辑器的「安全执行并刷新图表」按钮，验证 AST 网关与 ECharts 渲染链路。
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
