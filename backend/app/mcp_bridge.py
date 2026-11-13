# -*- coding: utf-8 -*-
"""D5：后端经 MCP 协议调用 mcp_server 的 doc_search（RAG / Chroma）。

复用 D3 的 agent/mcp_client.py 里的连接装配与返回归一化，不在后端重写 RAG 逻辑，
也不做普通函数直调：每次检索都经 stdio 拉起独立 MCP server 子进程，
用 LangChain 的 MultiServerMCPClient + load_mcp_tools 取回工具后调用。

uvicorn 以 `--app-dir backend` 启动时，项目根不一定在 sys.path，
故先手动把项目根插入，保证 `from agent.mcp_client import ...` 可用。
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

# mcp_bridge.py 位于 backend/app/，parents[2] 即项目根
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.mcp_client import build_connection, list_of, unwrap  # noqa: E402
from langchain_mcp_adapters.client import MultiServerMCPClient  # noqa: E402
from langchain_mcp_adapters.tools import load_mcp_tools  # noqa: E402

# 串行化：避免并发请求各自拉起一个 MCP server 子进程
_MCP_LOCK = asyncio.Lock()
# 单次 MCP 调用上限（秒），防止子进程 / Chroma 挂起拖死整个请求
_MCP_TIMEOUT = 25


async def _call_doc_search(query: str, part_no: str, top_k: int) -> list[dict[str, Any]]:
    """一次 MCP 会话：取工具 → 调用 doc_search → 用 unwrap/list_of 归一化命中列表。"""
    client = MultiServerMCPClient(build_connection())
    async with client.session("ecn_radar") as session:
        tools = await load_mcp_tools(session)
        tool = next((t for t in tools if t.name == "doc_search"), None)
        if tool is None:
            raise RuntimeError("MCP server 未暴露 doc_search 工具")
        raw = await tool.ainvoke(
            {"query": query, "part_no": part_no, "top_k": top_k}
        )
        result = unwrap(raw)
        return list_of(result, "hits")


async def search_documents(query: str, part_no: str, top_k: int) -> list[dict[str, Any]]:
    """经 MCP 协议检索工艺文档，返回可回链命中（file_name + page 均非空）。

    异常 / 超时一律向上传播并带可见原因，绝不静默降级、不伪造命中。
    """
    async with _MCP_LOCK:
        try:
            return await asyncio.wait_for(
                _call_doc_search(query, part_no, top_k), timeout=_MCP_TIMEOUT
            )
        except asyncio.TimeoutError as exc:
            raise RuntimeError(
                f"MCP doc_search 调用超时（超过 {_MCP_TIMEOUT}s）"
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"MCP doc_search 调用失败：{type(exc).__name__}: {exc}"
            ) from exc
