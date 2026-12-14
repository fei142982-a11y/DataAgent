from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import db_manager
from app.routers import health, history, query, schema


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        db_manager.open()
    except Exception:
        # 允许无数据库启动时通过 /api/health 暴露明确状态
        pass
    yield
    db_manager.close()


settings = get_settings()
app = FastAPI(
    title="DataAgent — 自然语言查数与 BI 可视化分析平台",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(schema.router)
app.include_router(query.router)
app.include_router(history.router)
