# DataAgent 项目协作规则

本项目是麻飞的校招核心工程作品之一：`DataAgent`（面向真实 PostgreSQL 业务表的自然语言查数 Text-to-SQL 与 BI 可视化分析平台）。

## 关键约定
- Python 虚拟环境固定在 `backend/.venv`（基于 Python 3.12，禁止使用系统 PATH 中的 Python 3.7）。
- 本地免 Docker PostgreSQL 17 工具在 `E:\Projects\_tools\pgsql`，启停统一通过 `scripts/pg-local.ps1`。
- 严禁把 `backend/.env` 中的真实 API Key 提交至 Git。
- 业务查询永远走最小权限只读账号 `dataagent_ro` + `sqlglot` AST 安全网关；审计写入走独立 `dataagent_audit` 账号。
- 修改后端核心逻辑后必须运行 `backend\.venv\Scripts\python.exe -m pytest backend\tests` 验证全部单测通过。
