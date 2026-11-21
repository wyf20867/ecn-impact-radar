# -*- coding: utf-8 -*-
"""A3｜指导书 / 工序卡检索（流程图节点 ①~⑦）。

① 接收候选集 → ② 构造全局多意图 query + 候选专属 query（模型只给解释，规则兜底）→
③ 调 ``doc_search``（MCP RAG）→ ④ 过滤 ``file_name`` 与 ``page`` 非空才可回链 →
⑤ 融合命中并按文档类型前缀分配依据 → ⑥ 无命中标 ``evidence_missing`` →
⑦ 输出带依据候选集。
兜底：转人工补录、样本进 badcase。写操作落 ``impact_item.evidence_*``（经 A4 落库）。

依据出处唯一口径：evidence_file + evidence_page 均非空，BOM 行号仅补充定位。
召回策略：多意图查询扩大文档覆盖面；分配时优先给有明确文档类型的候选，
同一 (file, page) 尽量只分配一次，避免所有候选都落到 top1 的同一份文件。
"""
from __future__ import annotations

import re
from typing import Any

from base import AgentResult, RunContext, record
from llm import query_chain, safe_json_invoke
from mcp_client import list_of, unwrap

# 召回优先：阈值往多列偏，只要 file + page 非空即算可回链命中
LOW_SCORE: float = 0.0

# 文件前缀 → 影响对象类型。用文件名做确定性分配，模型不参与命中决策。
TYPE_PREFIXES: dict[str, tuple[str, ...]] = {
    "WORK_INSTRUCTION": ("WI-", "SOP-"),
    "PROCESS_CARD": ("PC-",),
    "GAUGE_LIST": ("GL-",),
    "BOM_NODE": ("CN-", "WI-", "GL-", "PC-"),
}

# 边界文档候选：文件名不含零件号 / 正文补充替代料 / 通用检具多零件共用。
# 误列可接受，因此给这些文档独立候选槽，避免端到端漏召回。
COVERAGE_CANDIDATES: tuple[dict[str, str], ...] = (
    {"object_type": "WORK_INSTRUCTION", "ref_tpl": "工艺更改说明-{part}",
     "prefix": "CN-", "hint_label": "意图:工艺更改说明"},
    {"object_type": "WORK_INSTRUCTION", "ref_tpl": "通用装配点检表-{part}",
     "prefix": "SOP-", "hint_label": "意图:通用SOP"},
    {"object_type": "GAUGE_LIST", "ref_tpl": "通用检具清单-{part}",
     "prefix": "GL-COMMON-", "hint_label": "意图:检具清单"},
    # 换版后的作业指导书：旧版候选专属 query 会把 WI-A 分数抬高，
    # 因此这个槽只认「作业指导书换版」意图的命中，确保 B 版能进清单。
    {"object_type": "WORK_INSTRUCTION", "ref_tpl": "换版后作业指导书-{part}",
     "prefix": "WI-", "hint_label": "意图:作业指导书换版"},
)


def _has_evidence(c: dict[str, Any]) -> bool:
    """依据出处唯一口径：文件 + 页码均非空。"""
    return bool(str(c.get("evidence_file") or "").strip()) and bool(
        str(c.get("evidence_page") or "").strip()
    )


def _intent_queries(
    part_no: str, base_query: str, summary: str, keywords: list[str]
) -> list[tuple[str, str]]:
    """确定性生成多意图 query：(query, 标签)；标签供覆盖候选精确取用。"""
    op = re.search(r"OP\d+", summary, re.IGNORECASE)
    op_hint = op.group(0) if op else "压装"
    raw = [
        (base_query, "基础检索词"),
        (summary, "原文要点"),
        (" ".join([part_no] + keywords[:5]), "关键词"),
        (f"{part_no} 作业指导书 换版 压装顺序 扭矩上限", "意图:作业指导书换版"),
        (f"{part_no} 工序卡 {op_hint} 压装 气密测试", "意图:工序卡"),
        (f"{part_no} 检具清单 扭矩扳手 设定值 通规 尺寸抽检 通用检具", "意图:检具清单"),
        (f"{part_no} 工艺更改说明 换版 替代料 人工映射", "意图:工艺更改说明"),
        (f"{part_no} 装配 点检表 通用 SOP", "意图:通用SOP"),
    ]
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for q, label in raw:
        q = str(q or "").strip()[:200]
        if q and q not in seen:
            seen.add(q)
            out.append((q, label))
    return out


def _priority(c: dict[str, Any]) -> int:
    """有明确文档类型的候选先分配，BOM 节点最后兜底，提升依据文档多样性。"""
    if c.get("evidence_hint_prefix"):
        return 0
    return 0 if c.get("object_type") != "BOM_NODE" else 1


def _pick_hit(
    c: dict[str, Any], pool: list[dict[str, Any]], used: set[tuple[str, str]]
) -> dict[str, Any] | None:
    """按候选类型前缀挑最佳命中，优先未分配过的 (file, page)。"""
    prefixes = c.get("evidence_hint_prefix") or TYPE_PREFIXES.get(
        str(c.get("object_type") or ""), ()
    )
    hint_label = str(c.get("evidence_hint_label") or "")
    if hint_label:
        for prefix in prefixes:
            ranked = sorted(
                (h for h in pool if h["query_label"] == hint_label and h["file"].startswith(prefix)),
                key=lambda h: h["score"],
                reverse=True,
            )
            for h in ranked:
                if (h["file"], h["page"]) not in used:
                    return h
            if ranked:
                return ranked[0]
    for prefix in prefixes:
        ranked = sorted(
            (h for h in pool if h["file"].startswith(prefix)),
            key=lambda h: h["score"],
            reverse=True,
        )
        for h in ranked:
            if (h["file"], h["page"]) not in used:
                return h
        if ranked:
            return ranked[0]
    ranked = sorted(pool, key=lambda h: h["score"], reverse=True)
    for h in ranked:
        if (h["file"], h["page"]) not in used:
            return h
    return ranked[0] if ranked else None


async def run(ctx: RunContext, a2: AgentResult) -> AgentResult:
    """执行 A3，为缺依据候选补文件 + 页码，输出带依据候选集。"""
    src = a2.payload
    candidates = [dict(c) for c in src.get("candidates", [])]
    keywords = [str(k) for k in (src.get("keywords") or []) if str(k).strip()]
    summary = str(src.get("summary") or "")
    part_no = ctx.part_no

    # ② 模型只生成解释性检索词；失败回退确定性要点关键词
    missing = [c for c in candidates if not _has_evidence(c)]
    refs = "、".join(str(c.get("object_ref", "")) for c in missing[:12])
    query_fallback = {
        "query": " ".join([part_no] + keywords) or "作业指导书 工序卡 装配"
    }
    qparsed, mode = await safe_json_invoke(
        query_chain(),
        {"brief": summary or " ".join(keywords) or part_no, "refs": refs},
        query_fallback,
        enabled=ctx.use_llm,
    )
    base_query = str(qparsed.get("query") or query_fallback["query"]).strip()

    # 边界文档候选：若 A2 候选里没有对应归属，补一条待补依据候选。
    existing_refs = {str(c.get("object_ref") or "") for c in candidates}
    for cov in COVERAGE_CANDIDATES:
        ref = cov["ref_tpl"].format(part=part_no)
        if ref in existing_refs:
            continue
        candidates.append(
            {
                "object_type": cov["object_type"],
                "object_ref": ref,
                "evidence_file": "",
                "evidence_page": "",
                "evidence_bom_row": "",
                "evidence_ready": False,
                "source": "agent-coverage",
                "evidence_hint_prefix": cov["prefix"],
                "evidence_hint_label": cov["hint_label"],
                "reason": "边界文档覆盖候选，依据待 A3 用 doc_search 补齐",
            }
        )
        existing_refs.add(ref)

    tool_calls: list[dict[str, Any]] = []
    pool: dict[tuple[str, str], dict[str, Any]] = {}

    async def _search(query: str, label: str) -> None:
        """调一次 MCP doc_search，把可回链命中并入全局候选池。"""
        args: dict[str, Any] = {
            "query": str(query).strip()[:200],
            "part_no": part_no,
            "top_k": 5,
        }
        hits: list[dict[str, Any]] = []
        err = ""
        try:
            res = unwrap(await ctx.tools["doc_search"].ainvoke(args))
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
            {"tool": "doc_search", "label": label, "args": args, "hits": len(hits), "error": err}
        )
        for h in hits:
            file_name = str(h["file_name"])
            page = str(h["page"])
            key = (file_name, page)
            score = float(h.get("score", 0.0))
            if key not in pool or score > pool[key]["score"]:
                pool[key] = {
                    "file": file_name,
                    "page": page,
                    "score": score,
                    "excerpt": str(h.get("excerpt") or "")[:120],
                    "query_label": label,
                }

    # ③a 全局多意图检索：一次建池，供所有候选按类型 / 意图标签分配。
    for q, label in _intent_queries(part_no, base_query, summary, keywords):
        await _search(q, label)

    # ③b 候选专属检索：保留对象级召回，和全局池一起参与分配。
    for c in candidates:
        if _has_evidence(c):
            continue
        ref = str(c.get("object_ref") or "")
        await _search(f"{base_query} {ref}", f"候选：{ref[:24]}")

    all_hits = list(pool.values())
    used: set[tuple[str, str]] = set()
    evidenced_count = 0
    manual_supplement: list[dict[str, Any]] = []
    badcase: list[dict[str, Any]] = []

    for c in sorted(candidates, key=_priority):
        if _has_evidence(c):
            # 工具兜底已带有效依据的候选直接保留（不覆盖人工/历史出处）
            c["evidence_ready"] = True
            c["evidence_missing"] = False
            evidenced_count += 1
            continue
        hit = _pick_hit(c, all_hits, used)
        if hit:
            c["evidence_file"] = hit["file"]
            c["evidence_page"] = hit["page"]
            c["evidence_excerpt"] = hit["excerpt"]
            c["evidence_ready"] = True
            c["evidence_missing"] = False
            used.add((hit["file"], hit["page"]))
            evidenced_count += 1
        else:
            c["evidence_missing"] = True
            c["evidence_ready"] = False
            manual_supplement.append(
                {
                    "object_type": c.get("object_type"),
                    "object_ref": c.get("object_ref"),
                    "reason": "RAG 无命中，依据缺失，转人工补录",
                }
            )
            badcase.append({"query": base_query, "object_ref": c.get("object_ref")})

    payload: dict[str, Any] = {
        "candidates": candidates,
        "candidate_count": len(candidates),
        "evidenced_count": evidenced_count,
        "evidence_missing_count": len(manual_supplement),
        "manual_supplement": manual_supplement,
        "badcase": badcase,
        "rag_query": base_query,
        "unique_evidence_docs": sorted({h["file"] for h in all_hits}),
    }
    record(
        ctx,
        agent_id="A3",
        task_judgement="接收候选→多意图 query 建池→按类型前缀分配依据→补依据→标缺失→出带依据候选集",
        tool_choice="doc_search（MCP RAG，多意图 + 候选级，按 file+page 回链）",
        call_args={
            "base_query": base_query,
            "part_no": part_no,
            "per_query_top_k": 5,
            "coverage_candidates": len(COVERAGE_CANDIDATES),
        },
        call_result={
            "rag_calls": len(tool_calls),
            "unique_hits": len(all_hits),
            "evidenced_count": evidenced_count,
            "evidence_missing_count": len(manual_supplement),
        },
        writes=[] if int(ctx.ecn_id or 0) < 0 else ["impact_item.evidence_*（经 A4 落库，本节点只产出候选）"],  # ecn_id=-1 预览哨兵→零写入
        failure_handling="无命中标 evidence_missing 转人工补录，样本进 badcase；模型检索词失败回退关键词",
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
