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

# 串行化：同一个 MCP session 不支持并发 ainvoke，避免跨请求交错
_MCP_LOCK = asyncio.Lock()
# 单次 MCP 调用上限（秒），防止子进程 / Chroma 挂起拖死整个请求
_MCP_TIMEOUT = 25

# 进程内复用一个 MCP session：每次都新建 MultiServerMCPClient + stdio 子进程
# 会重复加载 Chroma，实测单次 5~6s；复用后首次建连，后续调用只剩向量查询耗时。
_CLIENT: MultiServerMCPClient | None = None
_SESSION_CM: Any = None
_SESSION: Any = None
_TOOLS: dict[str, Any] | None = None


async def _reset_session() -> None:
    """异常后丢弃当前会话，下一次调用重新拉起 MCP server。"""
    global _CLIENT, _SESSION_CM, _SESSION, _TOOLS
    cm = _SESSION_CM
    _CLIENT, _SESSION_CM, _SESSION, _TOOLS = None, None, None, None
    if cm is not None:
        try:
            await cm.__aexit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass


async def _get_doc_tool() -> Any:
    """懒加载并缓存 doc_search 工具；仍走 MCP 协议，不直调 server 函数。"""
    global _CLIENT, _SESSION_CM, _SESSION, _TOOLS
    if _TOOLS is not None:
        tool = _TOOLS.get("doc_search")
        if tool is not None:
            return tool
        await _reset_session()

    _CLIENT = MultiServerMCPClient(build_connection())
    _SESSION_CM = _CLIENT.session("ecn_radar")
    _SESSION = await _SESSION_CM.__aenter__()
    tools = await load_mcp_tools(_SESSION)
    _TOOLS = {t.name: t for t in tools}
    tool = _TOOLS.get("doc_search")
    if tool is None:
        await _reset_session()
        raise RuntimeError("MCP server 未暴露 doc_search 工具")
    return tool


async def _call_doc_search(query: str, part_no: str, top_k: int) -> list[dict[str, Any]]:
    """复用 MCP 会话调用 doc_search，用 unwrap/list_of 归一化命中列表。"""
    tool = await _get_doc_tool()
    raw = await tool.ainvoke(
        {"query": query, "part_no": part_no, "top_k": top_k}
    )
    return list_of(unwrap(raw), "hits")


def friendly_mcp_error(exc: BaseException) -> str:
    """把 MCP / 网络层异常翻成可操作的中文提示，不向用户抛堆栈。

    分类口径：
    - 连接断开 / 子进程退出 / 网络不可达 → 明确提示"连接中断，请重试或联系管理员"，
      对应项目四"工具无法调用、网络断开"的兜底要求；
    - 超时 → 保留原超时文案并给出重试建议；
    - 其它 → 仅回显异常类型与简述，不外泄堆栈、不把失败说成成功。
    """
    text = str(exc)
    lowered = text.lower()
    if any(k in lowered for k in (
        "connection", "broken pipe", "econnreset", "econnrefused",
        "unreachable", "disconnect", "eof", "connectionclosed", "transport",
        "进程已退出", "连接已断开",
    )):
        return "RAG 服务连接中断（网络或子进程不可用），请稍后重试；若持续失败请联系管理员。"
    if "超时" in text or "timeout" in lowered:
        return f"RAG 检索超时，请缩小检索范围后重试。详情：{text[:120]}"
    return f"RAG 工具暂时不可用：{type(exc).__name__}: {text[:120]}"


async def search_documents(query: str, part_no: str, top_k: int) -> list[dict[str, Any]]:
    """经 MCP 协议检索工艺文档，返回可回链命中（file_name + page 均非空）。

    异常 / 超时一律向上传播并带可见原因，绝不静默降级、不伪造命中；
    会话异常时重置一次并重试，避免偶发的 stdio 断连直接暴露给用户。
    """
    async with _MCP_LOCK:
        for attempt in range(2):
            try:
                return await asyncio.wait_for(
                    _call_doc_search(query, part_no, top_k), timeout=_MCP_TIMEOUT
                )
            except asyncio.TimeoutError as exc:
                await _reset_session()
                raise RuntimeError(
                    f"MCP doc_search 调用超时（超过 {_MCP_TIMEOUT}s）"
                ) from exc
            except Exception as exc:  # noqa: BLE001
                await _reset_session()
                if attempt == 0:
                    continue
                raise RuntimeError(
                    f"MCP doc_search 调用失败：{type(exc).__name__}: {exc}"
                ) from exc
        raise RuntimeError("MCP doc_search 调用失败：未知原因")
