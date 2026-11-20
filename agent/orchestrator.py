# -*- coding: utf-8 -*-
"""D4 编排器：一次 MCP session，依次跑 A1→A2→A3→A4→（闸门）→A5。

架构护栏：
- MCP 会话在编排器里开一次，把 ``by_name`` 工具表传给各智能体，不各自拉起 server；
- 状态机完全复用 ``backend/app/rules.py``，不另造一套；
- 人工确认闸门在提交会签之前（A4 默认拒绝），未确认停在 draft、跳过 A5；
- 不自动发布：logged→published 必须显式 publish=True 且 published_by 为真实用户；
- 代码中没有任何定时 / 后台 / 循环触发发布点。

CLI：
    uv run python agent/orchestrator.py --text "..." [--confirm engineer1]
        [--publish --published-by workshop1] [--safety] [--no-llm]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Any, AsyncIterator

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

from base import (
    DEFAULT_RUNLOG_PATH,
    AgentResult,
    ChangeLog,
    Ecn,
    ImpactItem,
    RunContext,
    Signoff,
    make_db,
)
from mcp_client import build_connection
from runlog import RunLogger

import a1_ecn_parser
import a2_bom_neighbor
import a3_doc_retriever
import a4_list_merger
import a5_signoff_ledger

# 演示默认文本：不含 ECN 编号，A1 会补带时间戳的唯一 ecn_no，保证重复运行幂等
DEFAULT_TEXT = (
    "本地复现用模拟数据｜B1-CAL-4821 版本 A 密封圈装配扭矩由 25N·m "
    "调整为 30N·m，需同步修订作业指导书"
)


@asynccontextmanager
async def open_tools() -> AsyncIterator[dict[str, Any]]:
    """开一次 MCP session，取回 5 个工具并按名字建表；退出时关闭会话与 server。

    复用 D3 ``mcp_client.build_connection()``，与 5/5 回归共用同一套连接配置。
    """
    client = MultiServerMCPClient(build_connection())
    async with client.session("ecn_radar") as session:
        tools = await load_mcp_tools(session)
        yield {tool.name: tool for tool in tools}


def _finalize(
    ctx: RunContext,
    results: dict[str, AgentResult],
    logger: RunLogger,
    errors: list[str],
) -> dict[str, Any]:
    """汇总结构化结果：最终状态一律以数据库为准，不依赖智能体自报。"""
    db = ctx.db
    ecn = db.query(Ecn).filter(Ecn.id == ctx.ecn_id).first() if ctx.ecn_id else None
    final_status = str(ecn.status) if ecn is not None else "none"
    impact_count = (
        db.query(ImpactItem).filter(ImpactItem.ecn_id == ctx.ecn_id).count()
        if ctx.ecn_id
        else 0
    )
    signoff_count = (
        db.query(Signoff).filter(Signoff.ecn_id == ctx.ecn_id).count()
        if ctx.ecn_id
        else 0
    )
    change_log_count = (
        db.query(ChangeLog).filter(ChangeLog.ecn_id == ctx.ecn_id).count()
        if ctx.ecn_id
        else 0
    )
    # llm_mode 汇总：任一用模型的智能体回退（或全程 use_llm=False）即标 rule_fallback
    modes = [r.llm_mode for r in results.values() if r.llm_mode != "not_used"]
    llm_mode = (
        "rule_fallback"
        if not modes or any(m == "rule_fallback" for m in modes)
        else "llm"
    )
    gated = any(bool(r.payload.get("gated")) for r in results.values())
    pending_confirm = next(
        (
            r.payload.get("pending_confirm", [])
            for r in results.values()
            if r.payload.get("gated")
        ),
        [],
    )
    ok = (not errors) and all(r.ok for r in results.values())
    # 运行记录独立核对：任一已登记的工具返回非 0 即为失败，避免只凭智能体自报成功
    runlog_ok = all(bool(rec.get("ok", True)) for rec in logger.records)
    return {
        "ok": ok and runlog_ok,
        "runlog_ok": runlog_ok,
        "gated": gated,
        "ecn_no": ctx.ecn_no,
        "ecn_id": ctx.ecn_id,
        "final_status": final_status,
        "impact_item_count": impact_count,
        "signoff_count": signoff_count,
        "change_log_count": change_log_count,
        "llm_mode": llm_mode,
        "agents": {name: asdict(r) for name, r in results.items()},
        "pending_confirm": pending_confirm,
        "runlog_path": str(logger.path),
        "runlog_records": logger.record_count,
        "tool_inventory": logger.tool_inventory(),
        "errors": errors,
    }


async def run_pipeline(
    ecn_text: str,
    *,
    confirmed_by: str | None = None,
    publish: bool = False,
    published_by: str | None = None,
    safety_flag: int = 0,
    use_llm: bool = True,
) -> dict[str, Any]:
    """跑完整条 ECN 动作链，返回结构化结果。

    除 ``ecn_text`` 外全部为关键字参数；``confirmed_by`` 为人工确认闸门凭证，
    缺省 None 即默认拒绝、停在 draft。``use_llm=False`` 强制全程规则策略（CI 复跑）。
    """
    # 运行记录写文件开关：selftest 反复运行时置 ECN_RUNLOG_ENABLED=0 只留内存
    logger = RunLogger(
        DEFAULT_RUNLOG_PATH,
        enabled=os.environ.get("ECN_RUNLOG_ENABLED", "1") != "0",
    )
    async with open_tools() as tools:
        db = make_db()
        try:
            ctx = RunContext(
                tools=tools,
                db=db,
                runlog=logger,
                confirmed_by=confirmed_by,
                publish=publish,
                published_by=published_by,
                safety_flag=int(safety_flag),
                use_llm=use_llm,
            )
            results: dict[str, AgentResult] = {}
            errors: list[str] = []

            # A1 ECN 要点解析
            r1 = await a1_ecn_parser.run(ctx, ecn_text)
            results["A1"] = r1
            if not r1.ok:
                errors.extend(r1.errors)
                return _finalize(ctx, results, logger, errors)

            # A2 BOM 邻域查询
            r2 = await a2_bom_neighbor.run(ctx, r1)
            results["A2"] = r2
            if not r2.ok:
                errors.extend(r2.errors)
                return _finalize(ctx, results, logger, errors)

            # A3 指导书/工序卡检索
            r3 = await a3_doc_retriever.run(ctx, r2)
            results["A3"] = r3
            if not r3.ok:
                errors.extend(r3.errors)
                return _finalize(ctx, results, logger, errors)

            # A4 影响清单合并 + 人工确认闸门
            r4 = await a4_list_merger.run(ctx, r3)
            results["A4"] = r4
            if not r4.ok:
                errors.extend(r4.errors)
                return _finalize(ctx, results, logger, errors)
            # 闸门默认拒绝：未确认则停 draft，绝不进入 A5、绝不提交、绝不推进状态
            if r4.payload.get("gated"):
                return _finalize(ctx, results, logger, errors)

            # A5 会签与台账（含安全件强拦截、人工发布）
            r5 = await a5_signoff_ledger.run(ctx, r4)
            results["A5"] = r5
            if not r5.ok:
                errors.extend(r5.errors)
            return _finalize(ctx, results, logger, errors)
        finally:
            db.close()


def main() -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="D4 ECN 影响雷达智能体流水线")
    parser.add_argument("--text", default=DEFAULT_TEXT, help="ECN 原文")
    parser.add_argument("--confirm", default=None, help="人工确认人（sys_user 真实用户）")
    parser.add_argument("--publish", action="store_true", help="显式人工发布开关")
    parser.add_argument("--published-by", default=None, help="发布人（真实用户）")
    parser.add_argument("--safety", action="store_true", help="标记为安全件")
    parser.add_argument("--no-llm", action="store_true", help="强制全程规则策略")
    args = parser.parse_args()

    result = asyncio.run(
        run_pipeline(
            args.text,
            confirmed_by=args.confirm,
            publish=args.publish,
            published_by=args.published_by,
            safety_flag=1 if args.safety else 0,
            use_llm=not args.no_llm,
        )
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
