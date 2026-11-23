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
    record,
)
from intent_router import DEFAULT_MODE, decide as decide_intent, retrieval_emphasis
from mcp_client import build_connection
from runlog import RunLogger

import a1_ecn_parser
import a2_bom_neighbor
import a3_doc_retriever
import a4_list_merger
import a5_signoff_ledger
import graph as langgraph_pipeline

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


def _build_plan(
    decision: dict[str, Any], a1_payload: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """基于 A1 要点 + 路由决策，用确定性规则生成 5 步执行计划（Plan & Execute 显式化）。

    计划只是"先规划再执行"的展示结构化结果：每步 ``{step, agent, action, depends_on}``，
    ``depends_on`` 为依赖的前置步号列表。生成过程不含 LLM 决策，也不改变 A1–A5 的
    实际执行顺序与业务判断；A1 失败时用占位文案，保证失败路径也有可展示的计划。
    """
    payload: dict[str, Any] = a1_payload or {}
    part_no: str = str(payload.get("part_no") or "").strip() or "（A1 待解析零件号）"
    version: str = (
        str(payload.get("part_version") or payload.get("version") or "").strip()
        or "（待解析版本）"
    )
    ecn_no: str = str(payload.get("ecn_no") or "").strip() or "（A1 自动补号）"
    mode: str = str(decision.get("mode") or DEFAULT_MODE)
    label: str = str(decision.get("label") or "常规 ECN 核对")
    emphasis: str = retrieval_emphasis(mode)
    agents: tuple[str, ...] = ("A1", "A2", "A3", "A4", "A5")
    actions: tuple[str, ...] = (
        f"解析 ECN 要点：零件号={part_no}、版本={version}、ECN={ecn_no}；"
        "关键字段由规则校验，模型只做抽取与解释",
        f"按 {part_no}/{version} 调 bom_neighborhood_query 查双向 BOM 邻域与历史同类"
        f"（侧重：{label}）",
        f"调 doc_search 多意图检索补依据 file+page（侧重：{emphasis}）",
        "合并候选并校验每条依据与 BOM_NODE+WORK_INSTRUCTION 必列两类，"
        "停在人工确认闸门（默认拒绝）",
        "校验四方会签顺序/本人签、安全件质量本人签，登记台账后停在人工发布闸门"
        "（默认不发布）",
    )
    return [
        {
            "step": idx + 1,
            "agent": agents[idx],
            "action": actions[idx],
            "depends_on": [idx] if idx > 0 else [],
        }
        for idx in range(len(agents))
    ]


def _preview_failure(
    stage: str,
    errors: list[str],
    decision: dict[str, Any],
    plan: list[dict[str, Any]],
    logger: RunLogger,
) -> dict[str, Any]:
    """召回失败时保留原有返回字段，并补齐 route/plan/Trace 供前端降级展示。"""
    return {
        "ok": False,
        "stage": stage,
        "errors": errors,
        "route": decision,
        "plan": plan,
        "steps": len(plan),
        "tool_inventory": logger.tool_inventory(),
        "runlog_path": str(logger.path),
    }


async def run_preview(
    ecn_text: str,
    *,
    use_llm: bool = True,
    safety_flag: int = 0,
    mode: str = "auto",
) -> dict[str, Any]:
    """只读预核对：跑 A1→A5 五步的"判断逻辑"，展示完整智能体链路的建议。

    A1–A3 真实调用只读 MCP 工具做召回与补依据；A4/A5 以"只读预检"方式展示
    智能体的规则判断（清单合规、闸门、四方会签、安全件质量签、人工发布闸门），
    与 rules.py 口径一致，但跳过所有写 MCP 调用。

    红线（务必守住）：
    - 只调只读 MCP 工具；A4/A5 预检是纯内存判断，不写任何业务表；
    - 不落影响项、不写会签、不写变更日志、不改 ECN 状态；
    - 不触发人工确认闸门与发布——签字/发布权始终留给人，仍由正式流程在页面完成。

    用途：给界面一个可演示"五个智能体各自干什么"的入口，不造测试垃圾单。

    ``mode`` 支持 ``auto``（关键词自动路由）与前端强制的
    ``routine/miss_scan/version_change``；路由只影响展示、检索侧重提示与 runlog
    决策留痕，不改变上面的任何业务红线。
    """
    # ① 确定性路由：纯关键词规则分流，不让模型选工具 / 选路径；失败路径也带 route/plan
    decision: dict[str, Any] = decide_intent(ecn_text, mode)
    plan: list[dict[str, Any]] = _build_plan(decision)
    logger = RunLogger(
        DEFAULT_RUNLOG_PATH,
        enabled=os.environ.get("ECN_RUNLOG_ENABLED", "1") != "0",
    )
    async with open_tools() as tools:
        db = make_db()
        try:
            ctx = RunContext(
                tools=tools, db=db, runlog=logger,
                confirmed_by=None, publish=False, published_by=None,
                safety_flag=int(safety_flag), use_llm=use_llm,
            )
            # ROUTER 段：任务判断=路由决策、工具选择=建议工具、写操作=[]；
            # 与其它段同样保留 6 段结构，前端可完整展示"先分流再执行"。
            record(
                ctx,
                agent_id="ROUTER",
                task_judgement=(
                    f"任务判断=路由决策：{decision['mode']}（{decision['label']}）；"
                    f"命中关键词：{'、'.join(decision['signals']) or '无'}"
                ),
                tool_choice=(
                    f"建议工具：{'、'.join(decision['tools'])}"
                    "（确定性关键词路由；不调用模型选工具、不改工具签名）"
                ),
                call_args={"mode_param": mode, "text_excerpt": ecn_text[:80]},
                call_result=decision,
                writes=[],  # 路由不写库，预览零写入
                failure_handling=(
                    "路由只决定展示/检索侧重，不改变 A1–A5 业务链；"
                    "非法或空输入默认 ROUTINE，可降级"
                ),
                llm_mode="not_used",
            )
            r1 = await a1_ecn_parser.run(ctx, ecn_text, persist=False)
            if not r1.ok:
                return _preview_failure("A1", r1.errors, decision, plan, logger)
            # A1 要点已出，按真实零件号/版本/ECN 号刷新确定性执行计划
            plan = _build_plan(decision, r1.payload)
            r2 = await a2_bom_neighbor.run(ctx, r1)
            if not r2.ok:
                return _preview_failure("A2", r2.errors, decision, plan, logger)
            r3 = await a3_doc_retriever.run(ctx, r2)
            if not r3.ok:
                return _preview_failure("A3", r3.errors, decision, plan, logger)

            candidates = list(r3.payload.get("candidates", []))
            evidenced = [c for c in candidates if str(c.get("evidence_file") or "") and str(c.get("evidence_page") or "")]

            # ---- A4 只读预检：清单合规（依据 + 必列两类）+ 人工确认闸门 ----
            # 与 backend/app/rules.py:assert_submit_rules 同口径的纯内存判断，不写库。
            types_present = {str(c.get("object_type") or "") for c in candidates}
            lack = [t for t in ("BOM_NODE", "WORK_INSTRUCTION") if t not in types_present]
            a4_pass = bool(evidenced) and not lack and len(evidenced) == len(candidates)
            record(
                ctx,
                agent_id="A4",
                task_judgement="接收带依据候选→校验每条依据(file+page)与必列两类→停人工确认闸门",
                tool_choice="rules.py:assert_submit_rules（只读预检，等价口径；不调 impact_item_write）",
                call_args={"candidate_count": len(candidates), "evidenced_count": len(evidenced)},
                call_result={
                    "依据齐全": len(evidenced) == len(candidates),
                    "必列类型缺失": lack,
                    "提交规则预检通过": a4_pass,
                },
                writes=[],  # 预览零写入
                failure_handling="未确认默认拒绝（HumanGate），绝不提交会签、绝不推进状态",
                llm_mode="not_used",
            )

            # ---- A5 只读预检：四方会签顺序 + 安全件质量签 + 人工发布闸门 ----
            # 展示智能体会如何核对签字人与发布条件；纯判断，不写 signoff/change_log。
            four = ["ENGINEER", "QUALITY", "PURCHASE", "WORKSHOP"]
            safety_ok = True  # 预览没有真实签字可核，安全件在此仅提示"须质量本人签"，不判定通过
            record(
                ctx,
                agent_id="A5",
                task_judgement="校验四方会签(按序、本人签)→安全件质量本人签硬校验→台账→人工发布闸门",
                tool_choice="rules.py:assert_quality_sign_for_logged（只读预检）+ 会签顺序/发布闸门口径",
                call_args={"signoff_order": four, "safety_flag": int(safety_flag), "publish": False},
                call_result={
                    "会签顺序": four,
                    "签字人必须本人": True,
                    "管理员不得代签": True,
                    "安全件须质量本人签": bool(safety_flag),
                    "安全件质量签可判定": False,  # 预览无真实签字，只给口径不判通过
                    "人工发布闸门": "publish=False → 停在 logged，绝不自动发布",
                },
                writes=[],  # 预览零写入
                failure_handling="缺签/假签不进 logged；发布必须真人显式触发且为真实 sys_user",
                llm_mode="not_used",
            )

            return {
                "ok": True,
                "ecn_no": r1.payload.get("ecn_no"),
                "part_no": r1.payload.get("part_no"),
                "part_version": r1.payload.get("part_version"),
                "summary": r1.payload.get("summary"),
                "candidate_count": len(candidates),
                "evidenced_count": len(evidenced),
                "candidates": [
                    {
                        "object_type": c.get("object_type"),
                        "object_ref": c.get("object_ref"),
                        "evidence_file": c.get("evidence_file") or "",
                        "evidence_page": c.get("evidence_page") or "",
                        "reason": c.get("reason") or "",
                    }
                    for c in evidenced[:30]
                ],
                "tool_calls": r3.payload.get("tool_calls", []),
                "a4_precheck_pass": a4_pass,  # 提交会签规则只读预检结果
                "a5_gate": "停在人工确认闸门；签字与发布由页面人工完成（红线）",
                "runlog_records": logger.record_count,
                # 项目三新增 Trace/Plan 字段（纯增量，旧字段一律保留）
                "route": decision,          # 第 1 步的确定性路由决策
                "plan": plan,               # 基于 A1 要点生成的 5 步确定性执行计划
                "steps": len(plan),         # 执行步数（计划步数 = 5）
                "tool_inventory": logger.tool_inventory(),  # 本次真实调用的工具清单
                "runlog_path": str(logger.path),            # 运行记录落点，便于现场核对
                # 逐条运行记录：任务判断→工具选择→调用参数→返回结果→写操作→失败处理，
                # 供界面现场展示"智能体怎么一步步干活"，答辩时可见而非只存在文件里。
                "runlog": [
                    {
                        "seq": rec.get("seq"),
                        "agent_id": rec.get("agent_id"),
                        "任务判断": rec.get("任务判断"),
                        "工具选择": rec.get("工具选择"),
                        "调用参数": rec.get("调用参数"),
                        "返回结果": rec.get("返回结果"),
                        "写操作": rec.get("写操作"),
                        "失败处理": rec.get("失败处理"),
                    }
                    for rec in logger.records
                ],
                "note": "只读预核对：A1–A3 真实召回、A4/A5 为规则预检（不写库），五步均可看；签字与发布仍由页面人工完成，未提交会签、未发布",
            }
        finally:
            db.close()


async def _run_sequential(
    ctx: RunContext, ecn_text: str
) -> tuple[dict[str, AgentResult], list[str]]:
    """原顺序编排（保留作对照与回退）：A1→A2→A3→A4→闸门→A5，失败/闸门即停。

    逻辑与图编排完全等价，业务判断仍在各 agent 与 rules.py，本函数只做顺序推进。
    """
    results: dict[str, AgentResult] = {}
    errors: list[str] = []

    r1 = await a1_ecn_parser.run(ctx, ecn_text)
    results["A1"] = r1
    errors.extend(r1.errors)
    if not r1.ok:
        return results, errors

    r2 = await a2_bom_neighbor.run(ctx, r1)
    results["A2"] = r2
    errors.extend(r2.errors)
    if not r2.ok:
        return results, errors

    r3 = await a3_doc_retriever.run(ctx, r2)
    results["A3"] = r3
    errors.extend(r3.errors)
    if not r3.ok:
        return results, errors

    r4 = await a4_list_merger.run(ctx, r3)
    results["A4"] = r4
    errors.extend(r4.errors)
    if not r4.ok:
        return results, errors
    # 闸门默认拒绝：未确认则停 draft，绝不进入 A5、绝不提交、绝不推进状态
    if r4.payload.get("gated"):
        return results, errors

    r5 = await a5_signoff_ledger.run(ctx, r4)
    results["A5"] = r5
    if not r5.ok:
        errors.extend(r5.errors)
    return results, errors


async def _run_graph(
    ctx: RunContext, ecn_text: str
) -> tuple[dict[str, AgentResult], list[str]]:
    """LangGraph 图编排：用 StateGraph 表达同样的顺序与闸门/失败分支。

    节点内部调用的仍是同一批 aN.run()，闸门与安全签判定完全不变；本函数只把图的
    状态投影回 (results, errors)，交给与顺序编排相同的 _finalize 汇总。
    """
    state = await langgraph_pipeline.run_graph(ctx, ecn_text)
    return dict(state["results"]), list(state["errors"])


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

    编排默认走 LangGraph（项目三能力项）；``ECN_USE_LANGGRAPH=0`` 可回退到原顺序
    实现作对照。两条路径产出相同的 (results, errors)，经同一 _finalize 汇总，
    闸门 / 安全件质量签 / 人工发布等红线逻辑不受影响。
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
            use_graph = os.environ.get("ECN_USE_LANGGRAPH", "1") != "0"
            runner = _run_graph if use_graph else _run_sequential
            results, errors = await runner(ctx, ecn_text)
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
