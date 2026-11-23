# -*- coding: utf-8 -*-
"""D3：用 LangChain 的 MCP 客户端适配器连接本项目独立 MCP server。

职责边界：本文件只负责「拉起 server → 取回工具 → 调用 → 校验返回」。
A1–A5 五个智能体的编排、人工确认点与流程图属于 D4，不在这里实现。
运行：uv run python agent/mcp_client.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

ROOT = Path(__file__).resolve().parents[1]
# 用当前进程解释器（sys.executable）而非硬编码 Windows venv 路径：
# 本地用 venv python 启动时它指向 .venv 解释器；Docker 容器内指向容器 python，
# 两者都能拉起 stdio MCP server，且提示信息不会污染 JSON-RPC 帧。
VENV_PY = Path(sys.executable)

# 工具名严格按 .workbuddy/specs/api_spec.md 与 .workbuddy/specs/requirements.md
EXPECTED_TOOLS = (
    "bom_neighborhood_query",
    "doc_search",
    "impact_item_write",
    "signoff_submit",
    "change_log_write",
)


def build_connection() -> dict[str, dict[str, Any]]:
    """以 stdio 拉起独立 MCP server。

    用 venv 解释器的绝对路径而非包管理器命令：包管理器的提示信息可能写到标准输出，
    会破坏 stdio 上的 JSON-RPC 帧。cwd 固定为项目根，保证 server 能找到语料与 Chroma 目录。
    """
    # 显式传环境：stdio 子进程未必继承宿主进程环境（Docker 里 DB_URL 指向 db:3306，
    # 若丢失则 mcp_server/config.py 回退到 127.0.0.1:3306 导致检索/写入全部连不上库）。
    child_env = {k: v for k, v in os.environ.items() if k in ("DB_URL", "TZ", "PYTHONUNBUFFERED")}
    return {
        "ecn_radar": {
            "transport": "stdio",
            "command": str(VENV_PY),
            "args": ["mcp_server/server.py"],
            "cwd": str(ROOT),
            "env": child_env or None,
        }
    }


def unwrap(raw: Any) -> dict[str, Any]:
    """把 LangChain tool 的返回值统一成 dict。

    适配器可能返回 dict、JSON 字符串，或 content block 列表，这里做一次归一化。
    """
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {"raw": parsed}
        except json.JSONDecodeError:
            return {"raw": raw}
    if isinstance(raw, list) and raw and isinstance(raw[0], dict) and "text" in raw[0]:
        return unwrap(raw[0]["text"])
    return {"raw": str(raw)}


def list_of(result: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """从统一返回 {code,msg,data} 中取出指定列表，兼容列表直接放在顶层的情况。"""
    data = result.get("data", result)
    if isinstance(data, dict):
        value = data.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    return []


async def run_demo() -> int:
    checks: list[bool] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append(ok)
        print(("[PASS] " if ok else "[FAIL] ") + name + (" :: " + detail if detail else ""))

    client = MultiServerMCPClient(build_connection())
    # 新版适配器不再把 client 本身作为上下文管理器，会话由 client.session() 管理
    async with client.session("ecn_radar") as session:
        # LangChain 侧拿到的已是标准 BaseTool，可直接按名字调用
        tools = await load_mcp_tools(session)
        by_name = {tool.name: tool for tool in tools}

        check(
            "5 个 MCP 工具经 LangChain 客户端全部可取回",
            all(name in by_name for name in EXPECTED_TOOLS),
            "names=" + str(sorted(by_name)),
        )

        # 业务库工具：候选影响对象（召回优先）
        bom = unwrap(
            await by_name["bom_neighborhood_query"].ainvoke(
                {"part_no": "B1-CAL-4821", "version": "A", "depth": 2}
            )
        )
        candidates = list_of(bom, "candidates")
        types = {str(item.get("object_type", "")) for item in candidates}
        check("业务库工具返回候选影响对象", len(candidates) > 0, "count=" + str(len(candidates)))
        check(
            "候选集含 BOM 节点与作业指导书（第 5 问 B 必列）",
            {"BOM_NODE", "WORK_INSTRUCTION"}.issubset(types),
            "types=" + str(sorted(types)),
        )

        # RAG 工具：每条命中必须可回链到文件 + 页码
        docs = unwrap(
            await by_name["doc_search"].ainvoke(
                {
                    "query": "作业指导书 密封圈 装配扭矩",
                    "part_no": "B1-CAL-4821",
                    "top_k": 5,
                }
            )
        )
        hits = list_of(docs, "hits")
        check("RAG 工具返回命中", len(hits) > 0, "count=" + str(len(hits)))
        check(
            "每条命中都可回链到文件 + 页码",
            bool(hits)
            and all(
                str(hit.get("file_name", "")).strip() and str(hit.get("page", "")).strip()
                for hit in hits
            ),
            "sample=" + json.dumps(hits[0], ensure_ascii=False)[:180] if hits else "无命中",
        )

    passed = sum(checks)
    failed = len(checks) - passed
    print("-" * 64)
    print(f"LangChain MCP 客户端结果：PASS {passed} / FAIL {failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_demo()))
