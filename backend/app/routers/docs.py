# -*- coding: utf-8 -*-
"""文档检索占位：D2 阶段不接 RAG，明确返回占位提示，不伪造检索结果。"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.deps import CurrentUser
from app.errors import ok

router = APIRouter(tags=["文档检索"])


@router.get("/docs/search")
def search_docs(
    current_user: CurrentUser,
    q: str = Query(default=""),
) -> dict:
    """D2 占位：RAG 由 D3 的 MCP 工具（doc_search）接入，此处返回明确提示。"""
    return ok(
        {
            "query": q,
            "items": [],
            "enabled": False,
            "placeholder": "RAG 由 D3 的 MCP 工具接入",
        }
    )
