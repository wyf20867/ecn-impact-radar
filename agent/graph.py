# -*- coding: utf-8 -*-
"""LangGraph 图编排（项目三能力项）｜A1→A2→A3→A4→（闸门）→A5。

设计边界（红线优先，务必先读）：
- 图只做「控制流」：节点顺序与条件分支（失败即停、A4 闸门默认拒绝则停）由 StateGraph 表达；
- A1–A5 的业务逻辑一个字不改——闸门（a4.HumanGate）、安全件质量签、append-only 会签、
  人工发布（publish=True + 真实用户）仍全部由各 agent 与 backend/app/rules.py 决定；
- 图不碰数据库连接的创建与关闭（由 orchestrator.run_pipeline 的 try/finally 负责）；
- 图不判定、不改写 ECN 状态，不触发任何发布点，不新增 MCP 工具，不改任何工具签名。
- 步数熔断（MAX_STEPS）：业务层计数，超过上限即停并转人工，不写库、不发布；
  这是 LangGraph 之外的一层显式护栏，回答「达到最大步数怎么收尾」，正常五步链不触发。

因此 LangGraph 的引入不改变任何业务口径与红线，只是把原先「顺序函数调用 + 提前 return」
显式建模成可观察的状态图（每个节点切换清晰、失败分支集中表达），便于答辩讲解与回归。
"""
from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

import a1_ecn_parser
import a2_bom_neighbor
import a3_doc_retriever
import a4_list_merger
import a5_signoff_ledger
from base import AgentResult, RunContext

# 五步链 A1→A2→A3→A4→A5 的正常上限；第 6 次节点进入即视为异常（如误加环），熔断转人工。
MAX_STEPS = 5


class PipelineState(TypedDict, total=False):
    """图编排状态：仅承载控制流所需字段，不含数据库连接与业务状态。"""

    ctx: RunContext
    ecn_text: str
    results: dict[str, AgentResult]
    errors: list[str]
    failed: bool
    stopped: bool  # 闸门暂停：语义是「等人工确认」，不是错误
    steps: int  # 已执行节点数，用于最大步数熔断


def _guard_steps(state: PipelineState) -> bool:
    """步数熔断：超过 MAX_STEPS 即标记 failed、记一条错误、不再执行任何节点。

    只写状态（failed/errors），不碰数据库、不写业务表、不发布；熔断后条件边导向 END，
    由 orchestrator._finalize 以数据库为准汇总——ecn 停在 draft，不写会签、不发布。
    """
    if int(state.get("steps", 0)) >= MAX_STEPS:
        state["failed"] = True
        state["errors"].append(
            f"达到最大步数 {MAX_STEPS}，图中止执行并转人工（未推进状态、未提交会签、未发布）"
        )
        return False
    state["steps"] = int(state.get("steps", 0)) + 1
    return True


def _record(state: PipelineState, agent_id: str, result: AgentResult) -> None:
    """把单个智能体结果写入状态；失败时累积错误并标记 failed。"""
    state["results"][agent_id] = result
    state["errors"].extend(result.errors)  # 与顺序编排一致：无论成败都收集 errors
    if not result.ok:
        state["failed"] = True


async def _node_a1(state: PipelineState) -> PipelineState:
    if not _guard_steps(state):
        return state
    r = await a1_ecn_parser.run(state["ctx"], state["ecn_text"])
    _record(state, "A1", r)
    return state


async def _node_a2(state: PipelineState) -> PipelineState:
    if not _guard_steps(state):
        return state
    r = await a2_bom_neighbor.run(state["ctx"], state["results"]["A1"])
    _record(state, "A2", r)
    return state


async def _node_a3(state: PipelineState) -> PipelineState:
    if not _guard_steps(state):
        return state
    r = await a3_doc_retriever.run(state["ctx"], state["results"]["A2"])
    _record(state, "A3", r)
    return state


async def _node_a4(state: PipelineState) -> PipelineState:
    if not _guard_steps(state):
        return state
    r = await a4_list_merger.run(state["ctx"], state["results"]["A3"])
    _record(state, "A4", r)
    # 闸门默认拒绝：未确认时 a4 返回 gated=True，图在此停下，绝不进入 A5。
    # 注意：这里只读取 a4 已算好的标志决定是否继续，不自行判定确认逻辑；
    # 闸门暂停置 stopped（非错误），与顺序编排「gated 即 return、errors 为空」语义一致。
    if bool(r.payload.get("gated")):
        state["stopped"] = True
    return state


async def _node_a5(state: PipelineState) -> PipelineState:
    if not _guard_steps(state):
        return state
    r = await a5_signoff_ledger.run(state["ctx"], state["results"]["A4"])
    _record(state, "A5", r)
    return state


def _after_a4(state: PipelineState) -> str:
    """A4 之后的条件分支：闸门暂停(stopped)或失败(failed) → END；否则 → A5。"""
    return END if state.get("failed") or state.get("stopped") else "A5"


def _after_node(state: PipelineState) -> str:
    """A1/A2/A3 之后的条件分支：失败即停，其余继续下一节点。"""
    return END if state.get("failed") else "continue"


def build_graph() -> Any:
    """编译并返回 A1–A5 状态图（可复用编译结果，节点本身无状态）。"""
    builder: StateGraph = StateGraph(PipelineState)
    builder.add_node("A1", _node_a1)
    builder.add_node("A2", _node_a2)
    builder.add_node("A3", _node_a3)
    builder.add_node("A4", _node_a4)
    builder.add_node("A5", _node_a5)

    builder.set_entry_point("A1")
    # A1→A2→A3：每个节点后用条件边实现「失败即停」
    for src, nxt in (("A1", "A2"), ("A2", "A3")):
        builder.add_conditional_edges(
            src,
            _after_node,
            {"continue": nxt, END: END},
        )
    # A3 成功进 A4；A3 失败即停
    builder.add_conditional_edges("A3", _after_node, {"continue": "A4", END: END})
    # A4 后：闸门暂停/失败 → END，否则 → A5（闸门在提交会签之前，红线）
    builder.add_conditional_edges("A4", _after_a4, {"A5": "A5", END: END})
    builder.add_edge("A5", END)
    return builder.compile()


async def run_graph(ctx: RunContext, ecn_text: str) -> PipelineState:
    """以 LangGraph 跑完整条链，返回与控制流等价的状态（不含 finalize 汇总）。

    由 orchestrator.run_pipeline 在同一 MCP session / db 生命周期内调用；本函数只负责
    把图跑起来，最终结构化结果仍由 orchestrator._finalize 以数据库为准生成，口径不变。
    """
    graph = build_graph()
    initial: PipelineState = {
        "ctx": ctx,
        "ecn_text": ecn_text,
        "results": {},
        "errors": [],
        "failed": False,
        "stopped": False,
        "steps": 0,
    }
    return await graph.ainvoke(initial)
