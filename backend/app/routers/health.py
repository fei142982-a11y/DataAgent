from __future__ import annotations

from fastapi import APIRouter

from app.config import get_settings
from app.db import db_manager

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    db_status: dict
    try:
        db_status = db_manager.health_check()
    except Exception as exc:
        db_status = {"postgres": "error", "detail": str(exc)}

    return {
        "status": "ok" if db_status.get("postgres") == "ok" else "degraded",
        "llm_configured": settings.has_valid_llm_key,
        "llm_model": settings.llm_model,
        "llm_base_url": settings.llm_base_url,
        "database": db_status,
        "guardrails": {
            "sql_max_rows": settings.sql_max_rows,
            "statement_timeout_ms": settings.sql_statement_timeout_ms,
            "max_reflexion_rounds": settings.agent_max_reflexion_rounds,
        },
    }
