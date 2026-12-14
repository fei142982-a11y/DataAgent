import { useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import { BarChart3, Download, ImageDown, LineChart, PieChart, Table as TableIcon } from "lucide-react";
import type { ChartRecommendation, ColumnSchema } from "../types";

interface Props {
  queryId: string;
  chart?: ChartRecommendation | null;
  columns: ColumnSchema[];
  rows: Record<string, unknown>[];
  truncated?: boolean;
}

type ViewMode = "auto" | "line" | "bar" | "pie" | "table";
const PALETTE = ["#1D4ED8", "#0F766E", "#D97706", "#7C3AED", "#DC2626", "#0284C7"];

function buildOverrideOption(
  mode: "line" | "bar" | "pie",
  columns: ColumnSchema[],
  rows: Record<string, unknown>[]
): Record<string, unknown> | null {
  if (!rows.length || !columns.length) return null;
  const numCols = columns.filter((c) => c.data_type === "number").map((c) => c.name);
  const dimCols = columns.filter((c) => c.data_type !== "number").map((c) => c.name);
  if (!numCols.length) return null;
  const xField = dimCols[0] || columns[0].name;
  const plotRows = rows.slice(0, 30);

  if (mode === "pie") {
    const metric = numCols[0];
    return {
      color: PALETTE,
      tooltip: { trigger: "item", formatter: "{b}: {c} ({d}%)" },
      legend: { bottom: 4 },
      series: [
        {
          name: metric,
          type: "pie",
          radius: ["40%", "68%"],
          center: ["50%", "46%"],
          itemStyle: { borderRadius: 5, borderColor: "#fff", borderWidth: 2 },
          data: plotRows.slice(0, 10).map((r) => ({
            name: String(r[xField] ?? "未知"),
            value: Number(r[metric] ?? 0),
          })),
        },
      ],
    };
  }

  const xData = plotRows.map((r) => String(r[xField] ?? ""));
  return {
    color: PALETTE,
    tooltip: { trigger: "axis" },
    legend: { top: 4 },
    grid: { left: 56, right: 24, top: 42, bottom: xData.length > 7 ? 52 : 36 },
    xAxis: {
      type: "category",
      data: xData,
      axisLabel: { rotate: xData.length > 7 ? 26 : 0, color: "#475569", fontSize: 11 },
    },
    yAxis: { type: "value", splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } } },
    series: numCols.slice(0, 3).map((field, idx) => ({
      name: field,
      type: mode,
      smooth: mode === "line",
      barMaxWidth: 36,
      itemStyle: { color: PALETTE[idx % PALETTE.length], borderRadius: mode === "bar" ? [4, 4, 0, 0] : 0 },
      data: plotRows.map((r) => r[field]),
    })),
  };
}

export function ChartCanvas({ queryId, chart, columns, rows, truncated }: Props) {
  const [viewMode, setViewMode] = useState<ViewMode>("auto");
  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    setViewMode("auto");
  }, [queryId]);

  const effectiveType = viewMode === "auto" ? chart?.chart_type || "table" : viewMode;

  const option = useMemo(() => {
    if (effectiveType === "table" || effectiveType === "kpi") return null;
    if (viewMode === "auto" && chart?.echarts_option && Object.keys(chart.echarts_option).length > 0) {
      return chart.echarts_option;
    }
    return buildOverrideOption(effectiveType, columns, rows);
  }, [effectiveType, viewMode, chart, columns, rows]);

  useEffect(() => {
    if (!option || !chartContainerRef.current) {
      if (instanceRef.current) {
        instanceRef.current.dispose();
        instanceRef.current = null;
      }
      return;
    }

    const inst = instanceRef.current || echarts.init(chartContainerRef.current);
    instanceRef.current = inst;
    inst.setOption(option, true);

    const observer = new ResizeObserver(() => {
      inst.resize();
    });
    observer.observe(chartContainerRef.current);

    return () => {
      observer.disconnect();
    };
  }, [option]);

  useEffect(() => {
    return () => {
      instanceRef.current?.dispose();
      instanceRef.current = null;
    };
  }, []);

  const handleExportPng = () => {
    if (!instanceRef.current) return;
    const url = instanceRef.current.getDataURL({
      type: "png",
      pixelRatio: 2,
      backgroundColor: "#ffffff",
    });
    const a = document.createElement("a");
    a.href = url;
    a.download = `dataagent-chart-${queryId.slice(0, 8)}.png`;
    a.click();
  };

  const handleExportCsv = () => {
    if (queryId) {
      window.open(`/api/history/${queryId}/csv`, "_blank");
      return;
    }
    if (!columns.length) return;
    const header = columns.map((c) => `"${c.name.replace(/"/g, '""')}"`).join(",");
    const body = rows
      .map((r) =>
        columns
          .map((c) => `"${String(r[c.name] ?? "").replace(/"/g, '""')}"`)
          .join(",")
      )
      .join("\n");
    const blob = new Blob(["\ufeff" + header + "\n" + body], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "dataagent-export.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const hasNumeric = columns.some((c) => c.data_type === "number");

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title">
            {chart?.title || "查询结果与动态图表"}
            <span className="tag-badge">
              {rows.length} 行{truncated ? " (上限截断)" : ""}
            </span>
          </div>
          {chart?.reason && (
            <div style={{ fontSize: 12, color: "#64748b", marginTop: 3 }}>{chart.reason}</div>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <button
            className={`btn btn-sm ${viewMode === "auto" ? "active" : ""}`}
            onClick={() => setViewMode("auto")}
          >
            智能推荐
          </button>
          {hasNumeric && rows.length >= 2 && (
            <>
              <button
                className={`btn btn-sm ${viewMode === "line" ? "active" : ""}`}
                onClick={() => setViewMode("line")}
              >
                <LineChart size={13} /> 折线
              </button>
              <button
                className={`btn btn-sm ${viewMode === "bar" ? "active" : ""}`}
                onClick={() => setViewMode("bar")}
              >
                <BarChart3 size={13} /> 柱状
              </button>
              <button
                className={`btn btn-sm ${viewMode === "pie" ? "active" : ""}`}
                onClick={() => setViewMode("pie")}
              >
                <PieChart size={13} /> 饼图
              </button>
            </>
          )}
          <button
            className={`btn btn-sm ${viewMode === "table" ? "active" : ""}`}
            onClick={() => setViewMode("table")}
          >
            <TableIcon size={13} /> 数据表
          </button>
          {option && (
            <button className="btn btn-sm" onClick={handleExportPng} title="导出高清 PNG 图表">
              <ImageDown size={13} /> PNG
            </button>
          )}
          {rows.length > 0 && (
            <button className="btn btn-sm" onClick={handleExportCsv} title="导出 CSV（Excel 兼容）">
              <Download size={13} /> CSV
            </button>
          )}
        </div>
      </div>

      {effectiveType === "kpi" && rows.length === 1 && (
        <div className="kpi-grid">
          {columns.map((c) => {
            const val = rows[0][c.name];
            const formatted =
              typeof val === "number" ? val.toLocaleString("zh-CN", { maximumFractionDigits: 2 }) : String(val ?? "-");
            return (
              <div key={c.name} className="kpi-card">
                <div className="kpi-label mono">{c.name}</div>
                <div className="kpi-value">{formatted}</div>
              </div>
            );
          })}
        </div>
      )}

      {option && (
        <div
          ref={chartContainerRef}
          style={{ width: "100%", height: 350, marginBottom: 14 }}
        />
      )}

      {rows.length > 0 ? (
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c.name} className="mono">
                    {c.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, rIdx) => (
                <tr key={rIdx}>
                  {columns.map((c) => {
                    const v = r[c.name];
                    const text =
                      v === null || v === undefined
                        ? "-"
                        : typeof v === "number"
                        ? v.toLocaleString("zh-CN", { maximumFractionDigits: 2 })
                        : String(v);
                    return <td key={c.name}>{text}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ padding: "24px 0", textAlign: "center", color: "#64748b", fontSize: 13 }}>
          本次查询返回 0 条结果。
        </div>
      )}
    </div>
  );
}
