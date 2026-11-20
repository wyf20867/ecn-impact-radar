# -*- coding: utf-8 -*-
"""FastAPI 应用入口：装配路由、统一返回与全局异常处理。

启动（从 backend 目录）：
    uv run uvicorn app.main:app --reload --port 8000
或从项目根：
    uv run uvicorn app.main:app --app-dir backend --reload --port 8000
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.errors import ok, register_exception_handlers
from app.routers import agent, audit, auth, change_logs, docs, ecn, impact_items, signoffs

app = FastAPI(
    title="ECN 影响雷达 API",
    version="D5",
    description=(
        "D5 后端：登录注册 + 统一返回 + 鉴权 + 三套以上 CRUD "
        "+ 服务端强制业务约束（状态机 / 依据出处 / 必列类型 / 安全件人工签）"
        "+ 经 MCP 协议的真实 RAG 文档检索与依据原文预览"
    ),
    # 保留默认 /docs（OpenAPI Swagger）与 /openapi.json，免登录可访问
)

# 仅本地复现：放宽跨域，方便前端 dev server 直连；工厂内网部署须收紧
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 统一异常处理：BizError / Pydantic V2 校验失败 / HTTPException / 兜底
register_exception_handlers(app)

# 路由注册（除 register / login / health / OpenAPI 外均需登录）
app.include_router(auth.router)
app.include_router(ecn.router)
app.include_router(impact_items.router)
app.include_router(signoffs.router)
app.include_router(change_logs.router)
app.include_router(docs.router)
app.include_router(audit.router)
app.include_router(agent.router)


@app.get("/health", tags=["运维"])
def health() -> dict:
    """健康检查：免登录。"""
    return ok({"status": "up", "stage": "D5"})
