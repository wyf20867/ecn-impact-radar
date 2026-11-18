# -*- coding: utf-8 -*-
"""A2｜BOM 邻域查询（流程图节点 ①~⑦）。

① 接收 A1 要点包 → ② 选工具 ``bom_neighborhood_query``（MCP 业务库只读）→
③ 传 ``part_no/version/depth=2`` → ④ 双向邻域 + 历史同类 ECN 候选 →
⑤ 召回优先补列 BOM_NODE 与 WORK_INSTRUCTION → ⑥ 标 evidence_ready=False
（BOM 行号不算依据）→ ⑦ 输出候选集。
兜底：超时/异常缩 depth 重试一次；工具连败两次转人工、样本留痕。

候选暂不落库（由 A4 统一经 MCP 写），但输出可观察的候选计数变化。
召回优先：漏列不可接受、误列可接受，阈值往「多列」偏。
"""
from __future__ import annotations

from typing import Any

from base import AgentResult, ObjectType, RunContext, record
from llm import reason_chain, safe_json_invoke
from mcp_client import list_of, unwrap

REQUIRED_TYPES: tuple[str, ...] = (
    ObjectType.BOM_NODE.value,
    ObjectType.WORK_INSTRUCTION.value,
)


def _placeholder(object_type: str, part_no: str) -> dict[str, Any]:
    """召回优先兜底补列：缺哪类必需对象就补一个待补依据的占位候选。"""
    return {
        "object_type": object_type,
        "object_ref": f"{part_no}/{object_type}",
        "evidence_file": "",
        "evidence_page": "",
        "evidence_bom_row": "",
        "evidence_ready": False,
        "source": "agent",
        "is_alternate": False,
        "layer": 0,
        "reason": "召回优先兜底补列（漏列不可接受），依据待 A3 用 doc_search 补齐",
    }


async def run(ctx: RunContext, a1: AgentResult) -> AgentResult:
    """执行 A2，输出候选集（不落库）。"""
    pkg = a1.payload
    part_no = str(pkg.get("part_no") or ctx.part_no)
    version = str(pkg.get("part_version") or ctx.part_version)
    base_args: dict[str, Any] = {"part_no": part_no, "version": version, "depth": 2}

    # ②③ 调 MCP 业务库工具；④ 候选由工具做双向邻域 + 历史同类 ECN 召回
    res: dict[str, Any] | None = None
    tried_depths: list[int] = []
    last_err = ""
    # 兜底：首次异常后缩 depth 重试；两次连败则转人工
    for params in (base_args, {**base_args, "depth": 1}):
        try:
            res = unwrap(await ctx.tools["bom_neighborhood_query"].ainvoke(params))
            tried_depths.append(int(params["depth"]))
            break
        except Exception as exc:
            last_err = str(exc)[:120]
            tried_depths.append(int(params["depth"]))
    if res is None:
        record(
            ctx,
            agent_id="A2",
            task_judgement="BOM 邻域工具连续两次失败，停止重试转人工录入",
            tool_choice="bom_neighborhood_query（两次均失败）",
            call_args=base_args,
            call_result={"error": last_err, "tried_depths": tried_depths},
            writes=[],
            failure_handling="工具连败两次停止重试，转人工录入，样本留痕",
            llm_mode="rule_fallback",
            tool_names=[],
        )
        return AgentResult(
            agent_id="A2",
            ok=False,
            payload={"need_human": True, "tried_depths": tried_depths},
            errors=["bom_neighborhood_query 连败两次，转人工录入"],
            llm_mode="rule_fallback",
        )

    candidates = [dict(c) for c in list_of(res, "candidates")]
    count_from_tool = len(candidates)
    count_from_api = res.get("data", {}).get("candidate_count") if isinstance(res.get("data"), dict) else None

    # ⑤ 召回优先补列两类必列对象（缺任一类后续 A4 的 assert_submit_rules 会拒提交）
    present = {str(c.get("object_type", "")) for c in candidates}
    recall_added = 0
    for object_type in REQUIRED_TYPES:
        if object_type not in present:
            candidates.append(_placeholder(object_type, part_no))
            recall_added += 1

    # ⑥ BOM 行号仅补充定位、不单独构成依据：无页码的邻域 BOM 候选统一标 False，待 A3 补
    for c in candidates:
        if c.get("object_type") == ObjectType.BOM_NODE.value and not str(
            c.get("evidence_page") or ""
        ).strip():
            c["evidence_ready"] = False
            c["evidence_page"] = ""
        c.setdefault("source", "agent")
        c.setdefault("is_alternate", False)

    # 解释用途：模型给一句人话理由（不参与召回决策），失败回退确定性说明
    refs = "、".join(str(c.get("object_ref", "")) for c in candidates[:12])
    reason_fallback = {
        "reason": "BOM 双向邻域与历史同类 ECN 候选，召回优先宁可多列不可漏列"
    }
    rparsed, mode = await safe_json_invoke(
        reason_chain(),
        {"part_no": part_no, "refs": refs},
        reason_fallback,
        enabled=ctx.use_llm,
    )
    llm_reason = str(rparsed.get("reason") or reason_fallback["reason"])

    # ⑦ 输出候选集，带可观察的候选计数变化
    payload: dict[str, Any] = {
        "candidates": candidates,
        "candidate_count": len(candidates),
        "count_from_tool": count_from_tool,
        "count_from_api": count_from_api,
        "count_after_recall": len(candidates),
        "recall_added": recall_added,
        "required_types_present": sorted(
            t for t in REQUIRED_TYPES if t in {str(c.get("object_type", "")) for c in candidates}
        ),
        "llm_reason": llm_reason,
        "keywords": list(pkg.get("keywords") or []),
        # A3 多意图查询需要原始变更要点，避免只靠零件号 + 泛化词检索
        "summary": str(pkg.get("summary") or ""),
    }
    record(
        ctx,
        agent_id="A2",
        task_judgement="接收要点包→选业务库工具→传 part_no/version/depth→双向邻域+历史候选→补列→标依据待补→出候选集",
        tool_choice="bom_neighborhood_query（MCP 业务库只读，召回优先）",
        call_args=base_args,
        call_result={
            "code": res.get("code"),
            "count_from_tool": count_from_tool,
            "count_after_recall": len(candidates),
            "recall_added": recall_added,
            "tried_depths": tried_depths,
        },
        writes=[],  # 候选暂不落库，由 A4 统一写
        failure_handling="超时/异常缩 depth 重试；连败两次转人工；补列两类必列对象",
        llm_mode=mode,
        tool_names=["bom_neighborhood_query"] * len(tried_depths),
    )
    return AgentResult(
        agent_id="A2",
        ok=True,
        payload=payload,
        writes=[],
        tool_calls=[
            {"tool": "bom_neighborhood_query", "args": base_args, "code": res.get("code")}
        ],
        llm_mode=mode,
    )
