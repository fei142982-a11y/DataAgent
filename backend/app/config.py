from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM settings (OpenAI-compatible)
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_model: str = "deepseek-chat"
    llm_timeout_sec: int = 60
    llm_temperature: float = 0.0

    # PostgreSQL dual-role isolation
    pg_readonly_dsn: str = "postgresql://dataagent_ro:dataagent_ro_pass@127.0.0.1:5432/dataagent"
    pg_audit_dsn: str = "postgresql://dataagent_audit:dataagent_audit_pass@127.0.0.1:5432/dataagent"
    pg_admin_dsn: str = "postgresql://postgres:postgres@127.0.0.1:5432/dataagent"

    # Guardrails & Agent strategy
    sql_max_rows: int = 500
    sql_statement_timeout_ms: int = 5000
    agent_max_reflexion_rounds: int = 3
    agent_max_pruned_tables: int = 5
    agent_fewshot_top_k: int = 3

    # Server
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def has_valid_llm_key(self) -> bool:
        key = (self.llm_api_key or "").strip()
        return bool(key) and key != "your_api_key_here" and not key.startswith("sk-placeholder")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
