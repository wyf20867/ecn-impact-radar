# -*- coding: utf-8 -*-
"""A3｜指导书 / 工序卡检索（流程图节点 ①~⑦）。

① 接收候选集 → ② 对缺依据候选构造 query（Qwen 生成检索词，失败回退要点关键词）→
③ 调 ``doc_search``（MCP RAG）→ ④ 过滤 ``file_name`` 与 ``page`` 非空才可回链 →
⑤ 命中则补 ``evidence_file`` / ``evidence_page`` → ⑥ 无命中或低分标
``evidence_missing`` → ⑦ 输出带依据候选集。
兜底：转人工补录、样本进 badcase。写操作落 ``impact_item.evidence_*``（经 A4 落库）。

依据出处唯一口径：evidence_file + evidence_page 均非空，BOM 行号仅补充定位。
"""
from __future__ import annotations

from typing import Any

from base import AgentResult, RunContext, record
from llm import query_chain, safe_json_invoke
from mcp_client import list_of, unwrap

# 召回优先：阈值往多列偏，只要 file + page 非空即算可回链命中
LOW_SCORE: float = 0.0


def _has_evidence(c: dict[str, Any]) -> bool:
    """依据出处唯一口径：文件 + 页码均非空。"""
    return bool(str(c.get("evidence_file") or "").strip()) and bool(
        str(c.get("evidence_page") or "").strip()
    )


async def run(ctx: RunContext, a2: AgentResult) -> AgentResult:
    """执行 A3，为缺依据候选补文件 + 页码，输出带依据候选集。"""
    src = a2.payload
    candidates = [dict(c) for c in src.get("candidates", [])]
    keywords = [str(k) for k in (src.get("keywords") or []) if str(k).strip()]
    part_no = ctx.part_no

    # ② 用模型生成一句检索词（解释用途），失败回退要点关键词；缺失候选清单用于构造 query
    missing = [c for c in candidates if not _has_evidence(c)]
    refs = "、".join(str(c.get("object_ref", "")) for c in missing[:12])
    query_fallback = {
        "query": " ".join([part_no] + keywords) or "作业指导书 工序卡 装配"
    }
    qparsed, mode = await safe_json_invoke(
        query_chain(),
        {"brief": " ".join(keywords) or part_no, "refs": refs},
        query_fallback,
        enabled=ctx.use_llm,
    )
    base_query = str(qparsed.get("query") or query_fallback["query"]).strip()

    tool_calls: list[dict[str, Any]] = []
    evidenced_count = 0
    manual_supplement: list[dict[str, Any]] = []
    badcase: list[dict[str, Any]] = []

    for c in candidates:
        if _has_evidence(c):
            # 工具兜底已带有效依据的候选直接保留（不覆盖人工/历史出处）
            c["evidence_ready"] = True
            c["evidence_missing"] = False
            evidenced_count += 1
            continue

        # ③ 对每个缺依据候选调 doc_search（MCP RAG）
        query = (base_query + " " + str(c.get("object_ref", ""))).strip()[:200]
        args: dict[str, Any] = {"query": query, "part_no": part_no, "top_k": 5}
        hits: list[dict[str, Any]] = []
        err = ""
        try:
            res = unwrap(await ctx.tools["doc_search"].ainvoke(args))
            # ④ 过滤：file_name 与 page 非空才可回链；低分（低于阈值）同样不计命中
            hits = [
                h
                for h in list_of(res, "hits")
                if str(h.get("file_name") or "").strip()
                and str(h.get("page") or "").strip()
                and float(h.get("score", 0.0)) >= LOW_SCORE
            ]
        except Exception as exc:
            err = str(exc)[:120]
        tool_calls.append(
            {"tool": "doc_search", "args": args, "hits": len(hits), "error": err}
        )

        if hits:
            # ⑤ 命中则补依据：文件 + 页码；excerpt 由命中原文规则截断，模型不参与决策
            hit = hits[0]
            c["evidence_file"] = str(hit["file_name"])
            c["evidence_page"] = str(hit["page"])
            c["evidence_excerpt"] = str(hit.get("excerpt") or "")[:120]
            c["evidence_ready"] = True
            c["evidence_missing"] = False
            evidenced_count += 1
        else:
            # ⑥ 无命中或低分标 evidence_missing，不进待签清单，转人工补录
            c["evidence_missing"] = True
            c["evidence_ready"] = False
            manual_supplement.append(
                {
                    "object_type": c.get("object_type"),
                    "object_ref": c.get("object_ref"),
                    "reason": "RAG 无命中或分数低于阈值，依据缺失，转人工补录",
                }
            )
            badcase.append({"query": query, "object_ref": c.get("object_ref")})

    # ⑦ 输出带依据候选集
    payload: dict[str, Any] = {
        "candidates": candidates,
        "candidate_count": len(candidates),
        "evidenced_count": evidenced_count,
        "evidence_missing_count": len(manual_supplement),
        "manual_supplement": manual_supplement,
        "badcase": badcase,
        "rag_query": base_query,
    }
    record(
        ctx,
        agent_id="A3",
        task_judgement="接收候选→为缺依据项构造检索词→调 RAG→按 file+page 过滤回链→补依据→标缺失→出带依据候选集",
        tool_choice="doc_search（MCP RAG，每条命中带 file_name + page）",
        call_args={"base_query": base_query, "part_no": part_no, "per_candidate_top_k": 5},
        call_result={
            "rag_calls": len(tool_calls),
            "evidenced_count": evidenced_count,
            "evidence_missing_count": len(manual_supplement),
        },
        writes=["impact_item.evidence_*（经 A4 落库，本节点只产出候选）"],
        failure_handling="无命中/低分标 evidence_missing 转人工补录，样本进 badcase；模型检索词失败回退关键词",
        llm_mode=mode,
        tool_names=["doc_search"] * len(tool_calls),
    )
    return AgentResult(
        agent_id="A3",
        ok=True,
        payload=payload,
        writes=["impact_item.evidence_*（经 A4）"],
        tool_calls=tool_calls,
        llm_mode=mode,
    )
