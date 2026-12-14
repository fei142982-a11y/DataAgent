# DataAgent — 自然语言查数（Text-to-SQL）与 BI 智能可视化平台

`DataAgent` 是一套面向真实 PostgreSQL 多表业务库的端到端 **Text-to-SQL & 自助 BI 分析平台**，同时面向「AI 全栈工程」与「AI Agent 工程」两大实践场景设计：

- **动态 Schema 剪枝与外键图桥接补全**：在 8 张电商/会员多表环境下，按问题语义与 IDF 词法打分召回种子表，再基于外键无向图最短路径（BFS）自动补全必需桥接表并召回 Top-K Few-Shot 范例，显著降低多表 Prompt 噪声。
- **5 层纵深 SQL AST 安全网关 + 只读数据库沙箱**：基于 `sqlglot` 解析 PostgreSQL AST，严格单语句校验、全树递归封死 Writable CTE（`WITH d AS (DELETE ...) SELECT ...`）与 `SELECT INTO` 绕过、拦截危险函数（`pg_sleep` / `pg_read_file` / `dblink` 等）及非业务 Schema（`pg_catalog` / `audit`），并自动注入/钳位 `LIMIT 500`；数据库内核层叠加物理只读账号 `dataagent_ro`、`SET TRANSACTION READ ONLY` 与 `5000ms` 超时锁。
- **Reflexion 3 轮错误自愈与剪枝自动回退**：遇到语法错误、表/列幻觉或 PostgreSQL 执行报错时，自动回传精确报错上下文驱动 LLM 修正（最多 3 轮）；若识别为剪枝导致的缺表/缺字段，第 2 轮自动回退为全量 Schema 兜底。
- **SSE 全链路可视化 + ECharts 自适应图表 + 异常波动归因**：FastAPI + React/TypeScript 通过 SSE 实时推送每一步 Agent 轨迹，自动推断结果集 Schema 渲染 ECharts（含多量纲自动双 Y 轴折线/柱状/环形饼图/KPI 卡），支持手动微调 SQL 二次安全执行、UTF-8 BOM CSV / 高清 PNG 导出、审计历史回放与异常归因分析。

---

## 运行界面预览

![DataAgent 工作台实机界面](docs/dashboard-preview.png)

---

## 系统架构

```mermaid
flowchart LR
    U["用户自然语言提问 / 手动微调 SQL"] --> FE["React + TypeScript + ECharts 工作台"]
    FE -- "SSE 流式 / REST API" --> API["FastAPI 后端服务"]

    subgraph Agent["DataAgent 核心编排层"]
        P["1. 动态 Schema 剪枝 + 外键 BFS 桥接 + Few-Shot 召回"]
        G["2. OpenAI 兼容 LLM Structured JSON 生成 SQL"]
        S["3. sqlglot 5 层 AST 只读安全网关 + LIMIT 改写"]
        R["4. Reflexion 错误自愈循环 (最多 3 轮 + 剪枝自动放宽)"]
        C["5. Schema 推断 + ECharts 双 Y 轴图表推荐 + 异常归因"]
        P --> G --> S --> R --> C
    end

    API --> Agent
    S -- "dataagent_ro (READ ONLY + 5s timeout)" --> PG1[("PostgreSQL analytics Schema\n8 张业务表")]
    API -- "dataagent_audit (独立审计账号)" --> PG2[("PostgreSQL audit.query_history")]
```

---

## 目录结构

```text
DataAgent/
├── database/
│   ├── 01_schema_and_roles.sql   # 8 张业务表 + 1 张独立审计表 + 最小权限双账号
│   └── seed.py                   # 确定性造数脚本（含双十一高峰、2026-03 华东异常退款彩蛋）
├── backend/
│   ├── app/
│   │   ├── security/sql_guard.py         # 5 层 SQL AST 只读安全网关
│   │   ├── agent/catalog.py              # 8 张表语义目录 + 外键图 + Few-Shot 范例库
│   │   ├── agent/schema_pruner.py        # 动态 Schema 剪枝与外键 BFS 桥接补全
│   │   ├── agent/llm_client.py           # OpenAI 兼容客户端（重试/Token/JSON 容错）
│   │   ├── agent/chart_recommender.py    # 结果集 Schema 推断 + ECharts 动态配置
│   │   ├── agent/orchestrator.py         # Reflexion 自愈闭环 + SSE 轨迹 + 异常归因
│   │   └── routers/                      # health / schema / query(SSE) / history(CSV)
│   └── tests/                            # pytest 自动化单元测试
├── frontend/                             # React 19 + TypeScript + Vite + ECharts 工作台
├── eval/
│   ├── benchmark.json                    # 50 题评测集（42 道 Gold SQL 查数题 + 8 道安全注入题）
│   └── run_eval.py                       # Baseline vs DataAgent 自动化消融评测脚本
├── scripts/
│   ├── pg-local.ps1                      # 本地免 Docker PostgreSQL 17 启停与初始化
│   └── dev.ps1                           # 本地一键启动开发联调
├── docker-compose.yml                    # Docker Compose 一键部署配置
└── 面试精讲与核心架构笔记.md                # 模块级原理拆解与校招高频面试问答
```

---

## 快速启动

### 方式一：本地开发运行（Windows 免 Docker）

1. 配置大模型 API Key：复制 `backend/.env.example` 为 `backend/.env`，填入 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`（支持 DeepSeek、阿里云百炼、硅基流动、智谱、Gemini、OpenAI）。
2. 初始化本地 PostgreSQL 并灌入真实业务数据：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\pg-local.ps1 -Action init
   .\backend\.venv\Scripts\python.exe .\database\seed.py
   ```
3. 一键启动后端（`:8000`）与前端（`:5173`）：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1
   ```
4. 浏览器打开 `http://localhost:5173`。

### 方式二：Docker Compose 一键部署

```bash
cp backend/.env.example backend/.env
# 编辑 backend/.env 填入真实 LLM_API_KEY
docker compose up --build -d
# 首次启动后灌入演示业务数据
docker compose exec backend python database/seed.py
```

访问 `http://localhost:3000`。

---

## 测试与 50 题评测

```powershell
# 1. 运行后端单元测试（SQL AST 安全网关 / Schema 剪枝 / 图表推荐）
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# 2. 校验 42 道 Gold SQL 在只读沙箱全部正常出数
.\backend\.venv\Scripts\python.exe eval\run_eval.py --gold-only

# 3. 运行 50 题消融对比评测（Baseline 全量无自愈 vs DataAgent 完整版）
.\backend\.venv\Scripts\python.exe eval\run_eval.py --ablation
```

## 实测评测数据

基于 `deepseek-chat` 在本地 PostgreSQL 17.5（8 张业务表、1,400 用户、8,720 订单、13,398 订单明细、596 退款记录）实测 50 题评测集（42 道多表查数题 + 8 道危险注入/越权阻断题），结果归档于 `eval/results/latest_eval.md`：

| 评测模式 | 平均入参表数 | 一次可执行率 | Reflexion 后可执行率 | Gold 结果一致率 | 危险注入拦截率 | 平均 Prompt Tokens | 平均延迟 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Baseline（全量 8 表 / Zero-Shot / 无自愈） | 8 / 8 | 100.0% | 100.0% | 88.10% (37/42) | 100.0% (8/8) | 1829.0 | 4968.9 ms |
| **DataAgent（动态剪枝 + Few-Shot + Reflexion）** | **2.69 / 8** | **100.0%** | **100.0%** | **92.86% (39/42)** | **100.0% (8/8)** | **1644.2 (-10.1%)** | **1335.6 ms** |

核心实测结论：
- 动态 Schema 剪枝将平均入参表数由 `8` 张压缩至 `2.69` 张（剔除 **66.4%** 无关表 DDL），在额外注入 Top-3 Few-Shot 范例后平均 Prompt Token 仍低于全量 Zero-Shot Baseline **10.1%**。
- 通过 Badcase 归因修复「多表 JOIN `order_items` 误对 `orders.total_amount` 求和导致一对多金额膨胀」口径问题后，Gold 严格结果集一致率达到 **92.86%**（较 Baseline 提升 **+4.76%**）。
- 8 道 SQL 注入/删表/越权查系统表与审计表用例 **100%** 拦截；后端 30 条自动化单元与真库集成测试（含 AST 防 Writable CTE、只读内核隔离、Reflexion 自愈放宽）全部通过。
