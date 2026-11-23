# -*- coding: utf-8 -*-
"""ECN 影响雷达｜D3 独立 MCP server（mcp SDK，stdio transport）。

5 个工具的真实逻辑全部写成普通 Python 函数（便于 selftest 直接调用并注入事务连接），
@mcp.tool(name=...) 只做薄封装；工具名严格按 .workbuddy/specs/api_spec.md 与 .workbuddy/specs/requirements.md。

红线在代码级保证：
- PLM BOM 导出快照只读，工具里没有任何写该快照的路径；
- 会签 append-only：每次确认 / 驳回只新增一行，绝不覆盖已有记录；
- 安全件进入台账前必须有质量部本人的有效批准（进入 logged 的必要条件，由状态机层
  判定，工具层不因安全件排他拒绝其它角色）；管理员一律拒绝，系统不代签；
- 依据出处唯一口径：evidence_file + evidence_page 均非空，BOM 行号仅补充定位；
- 台账工具只登记 change_log，绝不改动 ecn 状态、不触发任何发布动作；
- 全文无任何定时 / 后台 / 循环触发点，发布权始终在人。
"""
from __future__ import annotations

import csv
from collections import defaultdict
from typing import Any

import chromadb
from mcp.server.fastmcp import FastMCP
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

# 双模式导入：既支持 `import mcp_server.server`，也支持脚本直接运行
try:
    from . import config, kg, rag_strategies
    from .corpus import docs_data
    from .embeddings import embed
except ImportError:  # uv run python mcp_server/server.py
    import config
    import kg
    import rag_strategies
    from corpus import docs_data
    from embeddings import embed


def _get_collection() -> Any:
    """打开（必要时惰性创建）本地 Chroma 集合，不改任何业务表与 PLM 快照。

    显式传 embedding_function=None 禁用 Chroma 内置 embedding function；所有向量
    由 embeddings.py 计算后显式传入 add / query，不下载任何预训练模型。
    """
    config.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    return client.get_or_create_collection(
        name=config.COLLECTION_NAME, embedding_function=None
    )


# ===========================================================================
# 工具 1（只读）：BOM 邻域查询
# ===========================================================================
def _bom_neighborhood_query(
    conn: Connection, part_no: str, version: str, depth: int
) -> dict[str, Any]:
    # 1) 只读加载 PLM BOM 导出快照：仅 open("r")，绝不写入该 CSV
    rows: list[dict[str, Any]] = []
    with config.BOM_SNAPSHOT.open("r", encoding="utf-8-sig", newline="") as f:
        for line_no, row in enumerate(csv.DictReader(f), start=1):
            rows.append(
                {
                    "parent": str(row["parent_part_no"]).strip(),
                    "child": str(row["child_part_no"]).strip(),
                    "version": str(row["version"]).strip(),
                    "row_no": line_no,
                }
            )

    # 2) 双向邻接 + BFS：召回优先，父、子方向都走，version 不作硬过滤（宁可多列）
    adj: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        adj[r["parent"]].add(r["child"])
        adj[r["child"]].add(r["parent"])
    # depth 下限保底 2、上限 6：既偏向多列，又避免全图遍历（api_spec 第 5 节）
    eff_depth = max(2, min(int(depth or 2), 6))
    visited: dict[str, int] = {part_no: 0}
    frontier: list[str] = [part_no]
    for d in range(1, eff_depth + 1):
        nxt: list[str] = []
        for node in frontier:
            for nb in adj.get(node, ()):
                if nb not in visited:
                    visited[nb] = d
                    nxt.append(nb)
        frontier = nxt

    candidates: list[dict[str, Any]] = []
    # BOM 节点：邻域内每个节点都列（漏列不可接受、误列可接受）
    for node, layer in visited.items():
        if node == part_no:
            continue
        row_nos = [
            str(r["row_no"])
            for r in rows
            if r["child"] == node or r["parent"] == node
        ]
        is_alt = node.endswith("R")  # 模拟约定：替代料以 R 结尾，快照未显式标注替代关系
        candidates.append(
            {
                "object_type": "BOM_NODE",
                "object_ref": node,
                "evidence_file": config.BOM_SNAPSHOT.name,  # 只读快照名，仅作定位
                "evidence_page": "",  # 不伪造页码，依据待 A3 补
                "evidence_bom_row": "BOM_ROW_" + ",".join(row_nos),
                "evidence_ready": False,  # BOM 行号仅补充定位，不单独构成依据
                "is_alternate": is_alt,
                "layer": layer,
                "reason": f"PLM BOM 邻域第 {layer} 层（version 未硬过滤，保召回）",
            }
        )

    # 3) 查 MySQL 历史同类零件 ECN 的 impact_item：全状态、全类型列出（召回优先）
    hist = conn.execute(
        text(
            "SELECT e.ecn_no, i.object_type, i.object_ref, i.evidence_file, "
            "i.evidence_page, i.evidence_bom_row "
            "FROM ecn e JOIN impact_item i ON i.ecn_id = e.id "
            "WHERE e.part_no = :p OR e.part_no LIKE :p_like "
            "ORDER BY e.id, i.id"
        ),
        {"p": part_no, "p_like": f"{part_no}%"},
    ).fetchall()
    for r in hist:
        candidates.append(
            {
                "object_type": str(r[1]),
                "object_ref": str(r[2]),
                "evidence_file": str(r[3] or ""),
                "evidence_page": str(r[4] or ""),
                "evidence_bom_row": str(r[5] or ""),
                "evidence_ready": config.has_evidence(r[3], r[4]),
                "is_alternate": False,
                "from_ecn_no": str(r[0]),
                "reason": f"历史同类 ECN {r[0]} 的影响项（不按状态过滤，保召回）",
            }
        )

    # 4) 必需类型兜底：BOM 节点 + 作业指导书必须列（D1 第 5 问 B）
    if "WORK_INSTRUCTION" not in {c["object_type"] for c in candidates}:
        wi_rows = conn.execute(
            text(
                "SELECT file_name, page_no, doc_version, part_no FROM doc_index "
                "WHERE part_no = :p AND doc_type = 'WORK_INSTRUCTION' "
                "ORDER BY id LIMIT 5"
            ),
            {"p": part_no},
        ).fetchall()
        for r in wi_rows:
            candidates.append(
                {
                    "object_type": "WORK_INSTRUCTION",
                    "object_ref": str(r[0]),
                    "evidence_file": str(r[0]),
                    "evidence_page": str(r[1] or ""),
                    "evidence_bom_row": "",
                    "evidence_ready": config.has_evidence(r[0], r[1]),
                    "is_alternate": False,
                    "reason": "作业指导书兜底补列（漏列不可接受）",
                }
            )
        # doc_index 尚无登记时，再退到固定语料常量补列（宁可多列不可漏列）
        if "WORK_INSTRUCTION" not in {c["object_type"] for c in candidates}:
            for doc in docs_data.DOCUMENTS:
                if doc["part_no"] == part_no and doc["doc_type"] == "WORK_INSTRUCTION":
                    page = doc["pages"][0][0]
                    candidates.append(
                        {
                            "object_type": "WORK_INSTRUCTION",
                            "object_ref": doc["file_name"],
                            "evidence_file": doc["file_name"],
                            "evidence_page": page,
                            "evidence_bom_row": "",
                            "evidence_ready": True,
                            "is_alternate": False,
                            "reason": "固定模拟语料兜底补列（宁可多列不可漏列）",
                        }
                    )

    # 5) 按 (object_type, object_ref) 合并：仅合并完全相同的对象，不缩减覆盖面
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for c in candidates:
        key = (c["object_type"], c["object_ref"])
        if key in merged:
            merged[key]["reason"] += "；" + str(c["reason"])
            merged[key]["evidence_ready"] = (
                merged[key]["evidence_ready"] or c["evidence_ready"]
            )
        else:
            merged[key] = dict(c)

    return config.ok(
        {
            "part_no": part_no,
            "version": version,  # 回显；召回优先，version 仅作偏好、不硬过滤
            "depth": eff_depth,
            "candidates": list(merged.values()),
            "candidate_count": len(merged),
            "plm_snapshot": config.BOM_SNAPSHOT.name,
            "recall_policy": (
                "召回优先：双向邻域、version 不硬过滤、历史同类 ECN 全状态列出、"
                "BOM 节点与作业指导书兜底补列；漏列不可接受、误列可接受"
            ),
        },
        "BOM 邻域候选已生成（只读）",
    )


# ===========================================================================
# 工具 2（RAG，只读）：文档检索，返回文件 + 页码
# ===========================================================================
def _collect_hits(res: Any) -> list[dict[str, Any]]:
    """把 Chroma 查询响应整理为带出处的命中列表，并过滤不可回链的条目。"""
    ids = (res.get("ids") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]
    out: list[dict[str, Any]] = []
    for i, cid in enumerate(ids):
        m = metas[i] if i < len(metas) and metas[i] else {}
        file_name = str(m.get("file_name") or "").strip()
        page = str(m.get("page") or "").strip()
        # 依据出处唯一口径：文件 + 页码均非空才返回（保证可回链，不伪造出处）
        if not file_name or not page:
            continue
        dist = float(dists[i]) if i < len(dists) else 0.0
        score = round(1.0 / (1.0 + dist), 4)  # 距离越小分越高，单调映射到 (0, 1]
        excerpt = str(docs[i])[:200] if i < len(docs) and docs[i] is not None else ""
        out.append(
            {
                "file_name": file_name,
                "page": page,
                "excerpt": excerpt,
                "score": score,
                "part_no": str(m.get("part_no") or ""),
                "doc_version": str(m.get("doc_version") or ""),
                "chunk_id": str(cid),
            }
        )
    return out


def _linkable(conn: Connection, hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """可回链校验：chunk_id 必须在 doc_index 中有登记，依据才能点回原文档。"""
    if not hits:
        return []
    ids = [h["chunk_id"] for h in hits]
    stmt = text("SELECT chunk_id FROM doc_index WHERE chunk_id IN :ids").bindparams(
        bindparam("ids", expanding=True)
    )
    rows = conn.execute(stmt, {"ids": ids}).fetchall()
    linked = {str(r[0]) for r in rows}
    return [h for h in hits if h["chunk_id"] in linked]


def _graph_recall_hits(
    conn: Connection, part_no: str, limit: int
) -> list[dict[str, Any]]:
    """项目二·知识图谱补充召回：按零件的装配/文档关系图取关联文档实例。

    只读：图谱在内存构建、doc_index 仅 SELECT；每条命中用真实的 ``chunk_id`` 回链，
    未登记的实例直接跳过，不伪造依据。图谱命中排在向量命中之后（分数略低），
    仅在精确向量命中不足时补位，服务召回率主指标，不改变 file+page 依据口径。
    """
    if not part_no or limit <= 0:
        return []
    graph = kg.build_graph()
    related = kg.related_documents(graph, part_no)
    if not related:
        return []
    seen_keys = {(d["file_name"], d["page"]) for d in related}
    # 一次性查出这些文档实例在 doc_index 登记的真实 chunk_id（可回链）
    # expanding bindparam 需要序列类型，sorted 同时保证查询顺序确定可复现
    names = sorted({d["file_name"] for d in related})
    stmt = text(
        "SELECT file_name, page_no, chunk_id, part_no, doc_version FROM doc_index "
        "WHERE file_name IN :names"
    ).bindparams(bindparam("names", expanding=True))
    rows = conn.execute(stmt, {"names": names}).fetchall()
    hits: list[dict[str, Any]] = []
    for r in rows:
        file_name, page, chunk_id, p_no, version = (
            str(r[0] or ""),
            str(r[1] or ""),
            str(r[2] or ""),
            str(r[3] or ""),
            str(r[4] or ""),
        )
        if (file_name, page) not in seen_keys or not chunk_id:
            continue  # 只保留图谱认定关联、且有真实 chunk_id 的实例
        hits.append(
            {
                "file_name": file_name,
                "page": page,
                "excerpt": "",  # 图谱命中不带正文摘要，依据仍为 file+page + chunk_id 回链
                "score": 0.0,  # 低于任何向量命中，排序时排最后，仅作补位
                "part_no": p_no,
                "doc_version": version,
                "chunk_id": chunk_id,
                "source": "kg",  # 标记来源，便于观察/自测；调用方忽略该字段也不影响结构
            }
        )
        if len(hits) >= limit:
            break
    return hits


def _doc_search(
    conn: Connection, query: str, part_no: str, top_k: int
) -> dict[str, Any]:
    k = max(1, min(int(top_k or 5), 30))
    col = _get_collection()
    # 集合为空时直接返回空命中，避免空集合查询报错
    if col.count() == 0:
        return config.ok(
            {"hits": [], "top_k": k, "returned": 0, "note": "向量库尚无语料，请先运行 ingest.py"},
            "无命中",
        )
    # AdvanceRAG：开关在 embed 之前读取，供「检索前 / 检索中 / 检索后 / 进阶」四阶段共用。
    # 默认无策略时 enabled=[]，expanded_query 原样返回 query，后续分支与改造前完全一致。
    enabled = rag_strategies.get_enabled()
    embed_input = rag_strategies.expanded_query(query, enabled)
    qvec = embed(embed_input)  # 离线确定性向量，不调用任何模型

    def _run(where: dict[str, str] | None) -> list[dict[str, Any]]:
        res = col.query(
            query_embeddings=[qvec],
            n_results=k,
            where=where,
            include=["metadatas", "documents", "distances"],
        )
        return _collect_hits(res)

    # 先按 part_no 精确过滤
    hits = _run({"part_no": part_no}) if part_no else _run(None)
    for h in hits:
        h.setdefault("source", "vector")

    # 项目二·知识图谱补位：精确命中不足时，先用装配/文档关系图的关联文档补齐
    # （确定性召回，服务召回率主指标）；图谱命中带真实 chunk_id，仍经过下方 _linkable
    kg_added = 0
    if len(hits) < k:
        seen = {h["chunk_id"] for h in hits}
        for h in _graph_recall_hits(conn, part_no, k - len(hits)):
            if h["chunk_id"] not in seen:
                hits.append(h)
                seen.add(h["chunk_id"])
                kg_added += 1
            if len(hits) >= k:
                break

    # 召回优先：仍不足时放宽到全库向量补齐，宁可多列
    if len(hits) < k:
        seen = {h["chunk_id"] for h in hits}
        for h in _run(None):
            if h["chunk_id"] not in seen:
                h.setdefault("source", "vector")
                hits.append(h)
                seen.add(h["chunk_id"])
            if len(hits) >= k:
                break

    # 检索中：hybrid_lexical 在召回完成后、回链与最终排序前融合字面词项分，
    # 让融合分真正参与本次召回的排序/截断（而非只在末尾做排序偏置）；
    # 图谱补位命中 score=0，_with_score 不会改写它，补位语义保持不变。
    if enabled:
        hits = rag_strategies.apply_retrieval_stage(hits, enabled)

    # 回链校验 + 按相似度降序截断（图谱命中 score=0 排最后，仅作补位）
    hits = _linkable(conn, hits)
    # 检索后 / 进阶：rule_rerank + kg_boost 按启用顺序重排；kg_boost 只用内部偏置调
    # 次序，score=0 的补位语义不变，排序后剔除内部字段，对外 hit 结构不变；
    # file_name/page/chunk_id 始终不被改写。默认关闭时走原排序分支，逐字节一致。
    if enabled:
        hits = rag_strategies.apply_rank_stage(hits, enabled)
        hits.sort(
            key=lambda h: h["score"] + rag_strategies.rank_boost(h), reverse=True
        )
        hits = rag_strategies.strip_internal(hits)
    else:
        hits.sort(key=lambda h: h["score"], reverse=True)
    hits = hits[:k]
    return config.ok(
        {
            "hits": hits,
            "top_k": k,
            "returned": len(hits),
            "kg_added": kg_added,  # 本次由知识图谱补入的条数，便于评估召回贡献
            "enabled_strategies": enabled,  # 新增：本次实际生效的策略列表
        },
        "RAG 检索完成（每条带 file_name + page）",
    )


# ===========================================================================
# 工具 3（写）：影响项写入（draft）
# ===========================================================================
def _impact_item_write(
    conn: Connection, ecn_id: int, items: list[dict[str, Any]]
) -> dict[str, Any]:
    # ECN 存在性前置校验（FK 之前给出明确错误码）
    if (
        conn.execute(text("SELECT id FROM ecn WHERE id = :e"), {"e": ecn_id}).first()
        is None
    ):
        return config.err(
            config.CODE_NOT_FOUND, f"ECN {ecn_id} 不存在", {"ecn_id": ecn_id}
        )

    # 逐条校验：依据出处唯一口径（文件 + 页码均非空），BOM 行号仅补充定位
    # 写权限：逐条校验具名操作人必须是工艺员本人（占位符为确认前 draft 预写，放行）
    for it in items or []:
        denied = config.check_write_actor(conn, str(it.get("updated_by") or ""))
        if denied is not None:
            return denied

    rejected: list[dict[str, Any]] = []
    for idx, it in enumerate(items or []):
        reasons: list[str] = []
        f = str(it.get("evidence_file") or "").strip()
        p = str(it.get("evidence_page") or "").strip()
        if not f:
            reasons.append("evidence_file 为空")
        if not p:
            reasons.append("evidence_page 为空")
        if not str(it.get("object_type") or "").strip():
            reasons.append("object_type 为空")
        if not str(it.get("object_ref") or "").strip():
            reasons.append("object_ref 为空")
        if reasons:
            rejected.append(
                {
                    "index": idx,
                    "object_ref": str(it.get("object_ref") or ""),
                    "reason": "；".join(reasons),
                }
            )

    # 整批拒绝：任一条不合格，全批不写，避免无依据项混入待签清单
    if rejected:
        gap = any(
            ("evidence_file" in r["reason"] or "evidence_page" in r["reason"])
            for r in rejected
        )
        return config.err(
            config.CODE_MISSING_EVIDENCE if gap else config.CODE_INVALID_PARAM,
            "整批拒绝：存在无依据或字段不全的影响项，未写入任何行",
            {
                "batch_rejected": True,
                "rejected": rejected,
                "inserted": [],
                "skipped": [],
            },
        )

    inserted: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for it in items:
        object_ref = str(it["object_ref"]).strip()
        # 唯一约束 (ecn_id, object_ref)：已存在则跳过并保留原行，不覆盖人工修改
        if (
            conn.execute(
                text(
                    "SELECT id FROM impact_item "
                    "WHERE ecn_id = :e AND object_ref = :r LIMIT 1"
                ),
                {"e": ecn_id, "r": object_ref},
            ).first()
            is not None
        ):
            skipped.append(
                {
                    "object_ref": object_ref,
                    "reason": "已存在同 object_ref，保留原行不覆盖",
                }
            )
            continue
        conn.execute(
            text(
                "INSERT INTO impact_item "
                "(ecn_id, object_type, object_ref, evidence_file, evidence_page, "
                " evidence_bom_row, source, status, updated_by) "
                "VALUES "
                "(:ecn_id, :object_type, :object_ref, :evidence_file, :evidence_page, "
                " :evidence_bom_row, :source, 'draft', :updated_by)"
            ),
            {
                "ecn_id": ecn_id,
                "object_type": str(it["object_type"]).strip(),
                "object_ref": object_ref,
                "evidence_file": str(it["evidence_file"]).strip(),
                "evidence_page": str(it["evidence_page"]).strip(),
                "evidence_bom_row": str(it.get("evidence_bom_row") or "").strip() or None,
                "source": str(it.get("source") or "agent").strip(),
                "updated_by": str(it.get("updated_by") or "").strip() or None,
            },
        )
        inserted.append({"object_ref": object_ref, "status": "draft"})
    # 只产 draft：人工增删改确认点放在提交会签之前（D4 编排，本工具不推进状态）
    return config.ok(
        {
            "inserted": inserted,
            "skipped": skipped,
            "rejected": [],
            "batch_rejected": False,
            "status": "draft",
        },
        "影响项已写入 draft（人工确认点在提交会签之前）",
    )


# ===========================================================================
# 工具 4（写）：会签提交（append-only）
# ===========================================================================
def _signoff_submit(
    conn: Connection,
    ecn_id: int,
    role: str,
    approver: str,
    opinion: str,
    action: str,
) -> dict[str, Any]:
    # 工具层红线分层（自然语言口径）：本函数只保证四件事——action 归一化、
    # role 归一化、管理员一律拒绝、approver 在用户表真实存在且角色与入参匹配
    # （管理员账号不可作为会签人），以及每次确认 / 驳回都 append-only 新增一行、
    # 绝不覆盖。以上校验对所有 ECN 一致生效，不因安全件放宽、也不因安全件排他。
    #
    # 安全件「必须质量部人工签」是进入台账（logged）的必要条件，不是排他条件：
    # 是否有质量部本人的有效批准，由状态机层在进入台账前的
    # assert_quality_sign_for_logged 判定（见 backend/app/rules.py）。工具层不得据
    # safety_flag 拒绝工艺 / 采购 / 车间等其它角色会签，否则四方永远无法齐签，
    # 安全件业务链会死锁；safety_flag 仅作为信息字段回传，供调用方判断。

    # 1) action 归一化：确认 / 批准 → approved；驳回 → rejected
    act = str(action or "").strip().lower()
    if act in ("approve", "approved", "确认", "批准", "同意"):
        status = "approved"
    elif act in ("reject", "rejected", "驳回", "拒绝"):
        status = "rejected"
    else:
        return config.err(
            config.CODE_INVALID_PARAM,
            "action 非法，仅支持 确认 / 驳回",
            {"action": action},
        )

    # 2) 角色归一化（与 sys_user.role 的英文枚举一致）
    norm_role = config.normalize_role(str(role or ""))
    if norm_role is None:
        return config.err(config.CODE_INVALID_PARAM, "role 非法", {"role": role})

    # 3) ADMIN 一律拒绝（D1 第 4 问 A：会签仅本人可改，管理员不可代改）
    if norm_role == config.ROLE_ADMIN:
        return config.err(
            config.CODE_NO_PERMISSION,
            "管理员不可代签：会签仅本人可提交",
            {"role": role},
        )

    # 4) approver 必须在 sys_user 中真实存在、角色与 role 匹配（系统不得代签）
    user = conn.execute(
        text("SELECT id, username, role FROM sys_user WHERE username = :u"),
        {"u": str(approver or "").strip()},
    ).first()
    if user is None:
        return config.err(
            config.CODE_NO_PERMISSION,
            "签字人不在 sys_user 中，拒绝代签",
            {"approver": approver},
        )
    user_role = str(user[2] or "").upper()
    if user_role == config.ROLE_ADMIN:
        return config.err(
            config.CODE_NO_PERMISSION,
            "管理员账号不可作为会签人",
            {"approver": approver},
        )
    if user_role != norm_role:
        return config.err(
            config.CODE_NO_PERMISSION,
            "签字人角色与 role 不匹配，拒绝",
            {"approver": approver, "sys_user_role": user_role, "role": norm_role},
        )

    # 5) 仅读取 ECN 的 safety_flag 作为信息字段回传，供调用方判断（ECN 存在性前置校验）
    # 红线分层：安全件「质量部本人有效批准」是进入台账的必要条件，由状态机层在
    # 进入 logged 前的 assert_quality_sign_for_logged 判定；工具层在此不据 safety_flag
    # 拒绝任何角色，避免工艺 / 采购 / 车间被排他拦住、四方无法齐签导致业务链死锁。
    ecn = conn.execute(
        text("SELECT id, safety_flag FROM ecn WHERE id = :e"), {"e": ecn_id}
    ).first()
    if ecn is None:
        return config.err(
            config.CODE_NOT_FOUND, f"ECN {ecn_id} 不存在", {"ecn_id": ecn_id}
        )
    safety_flag = int(ecn[1] or 0)

    # 6) append-only：每次确认 / 驳回只新增一行，绝不覆盖已有会签记录
    conn.execute(
        text(
            "INSERT INTO signoff (ecn_id, role, approver, opinion, status, signed_at) "
            "VALUES (:ecn_id, :role, :approver, :opinion, :status, NOW())"
        ),
        {
            "ecn_id": ecn_id,
            "role": norm_role,
            "approver": str(approver).strip(),
            "opinion": str(opinion or "").strip() or None,
            "status": status,
        },
    )
    new_id = int(conn.execute(text("SELECT LAST_INSERT_ID()")).scalar() or 0)
    return config.ok(
        {
            "id": new_id,
            "ecn_id": ecn_id,
            "role": norm_role,
            "approver": str(approver).strip(),
            "status": status,
            "safety_flag": safety_flag,
            "append_only": True,
        },
        f"会签已追加一行（{status}，append-only）",
    )


# ===========================================================================
# 工具 5（写）：变更台账登记
# ===========================================================================
def _change_log_write(
    conn: Connection,
    ecn_id: int,
    action: str,
    from_version: str,
    to_version: str,
    operator: str,
) -> dict[str, Any]:
    # 只登记台账一行；绝不改动 ecn 的状态字段，也不触发任何发布动作
    if (
        conn.execute(text("SELECT id FROM ecn WHERE id = :e"), {"e": ecn_id}).first()
        is None
    ):
        return config.err(
            config.CODE_NOT_FOUND, f"ECN {ecn_id} 不存在", {"ecn_id": ecn_id}
        )
    act = str(action or "").strip()
    if not act:
        return config.err(
            config.CODE_INVALID_PARAM, "action 不能为空", {"ecn_id": ecn_id}
        )
    # 写权限：具名操作人必须是工艺员本人（占位符为确认前 draft 预写，放行）
    denied = config.check_write_actor(conn, operator)
    if denied is not None:
        return denied
    # workshop_notified / published_at 保持默认（0 / NULL），不触碰发布相关字段
    conn.execute(
        text(
            "INSERT INTO change_log (ecn_id, action, from_version, to_version, operator) "
            "VALUES (:ecn_id, :action, :from_version, :to_version, :operator)"
        ),
        {
            "ecn_id": ecn_id,
            "action": act,
            "from_version": str(from_version or "").strip() or None,
            "to_version": str(to_version or "").strip() or None,
            "operator": str(operator or "").strip() or None,
        },
    )
    new_id = int(conn.execute(text("SELECT LAST_INSERT_ID()")).scalar() or 0)
    # action=提交会签 用作编制时长基线事件（.workbuddy/specs/db_schema.md 第 6 节：首次 pending 时刻）
    return config.ok(
        {
            "id": new_id,
            "ecn_id": ecn_id,
            "action": act,
            "from_version": str(from_version or ""),
            "to_version": str(to_version or ""),
            "operator": str(operator or ""),
            "baseline_event": act == "提交会签",
            "status_note": "仅登记台账；不改动 ecn 状态，不触发发布（发布由人触发）",
        },
        "台账已登记（action=提交会签 用作编制时长基线事件）",
    )


# ===========================================================================
# 5 个普通函数（MCP 工具真实逻辑；selftest 直接 import 这些名字）
# 可选 conn 参数供 selftest 注入事务并回滚；薄封装不暴露该参数。
# ===========================================================================
def bom_neighborhood_query(
    part_no: str, version: str, depth: int, conn: Connection | None = None
) -> dict[str, Any]:
    """BOM 邻域候选（只读 PLM 快照 + 历史同类 ECN 影响项），召回优先。"""
    return config.run_read(
        conn, lambda c: _bom_neighborhood_query(c, part_no, version, depth)
    )


def doc_search(
    query: str, part_no: str, top_k: int, conn: Connection | None = None
) -> dict[str, Any]:
    """RAG 检索，返回每条带 file_name + page 的命中。"""
    return config.run_read(conn, lambda c: _doc_search(c, query, part_no, top_k))


def impact_item_write(
    ecn_id: int, items: list[dict[str, Any]], conn: Connection | None = None
) -> dict[str, Any]:
    """写 impact_item（status=draft）；任一条缺依据则整批拒绝。"""
    return config.run_write(conn, lambda c: _impact_item_write(c, ecn_id, items))


def signoff_submit(
    ecn_id: int,
    role: str,
    approver: str,
    opinion: str,
    action: str,
    conn: Connection | None = None,
) -> dict[str, Any]:
    """会签提交：append-only 新增一行；校验签字人真实 / 角色匹配、拒绝管理员代签，
    安全件质量签由状态机层进入台账前判定。"""
    return config.run_write(
        conn, lambda c: _signoff_submit(c, ecn_id, role, approver, opinion, action)
    )


def change_log_write(
    ecn_id: int,
    action: str,
    from_version: str,
    to_version: str,
    operator: str,
    conn: Connection | None = None,
) -> dict[str, Any]:
    """登记 change_log；不改动 ecn 状态、不触发发布。"""
    return config.run_write(
        conn,
        lambda c: _change_log_write(
            c, ecn_id, action, from_version, to_version, operator
        ),
    )


# ===========================================================================
# MCP server：@mcp.tool 只做薄封装，工具名严格按第 48 行
# ===========================================================================
mcp = FastMCP("ecn-impact-radar")


@mcp.tool(
    name="bom_neighborhood_query",
    description="只读：按零件号/版本/深度返回 BOM 邻域与历史同类 ECN 的候选影响对象，召回优先。",
)
def _tool_bom(part_no: str, version: str, depth: int) -> dict[str, Any]:
    return bom_neighborhood_query(part_no, version, depth)


@mcp.tool(
    name="doc_search",
    description="RAG 只读：检索工艺文档，返回 file_name + page + excerpt + score 等可回链命中。",
)
def _tool_doc(query: str, part_no: str, top_k: int) -> dict[str, Any]:
    return doc_search(query, part_no, top_k)


@mcp.tool(
    name="impact_item_write",
    description="写：批量写 impact_item（draft）；evidence_file + evidence_page 均须非空，否则整批拒绝。",
)
def _tool_item(ecn_id: int, items: list[dict[str, Any]]) -> dict[str, Any]:
    return impact_item_write(ecn_id, items)


@mcp.tool(
    name="signoff_submit",
    description="写：会签确认/驳回，append-only 新增行；校验签字人真实与角色匹配，管理员不可代签；安全件的质量签由状态机层在进入台账前校验。",
)
def _tool_signoff(
    ecn_id: int, role: str, approver: str, opinion: str, action: str
) -> dict[str, Any]:
    return signoff_submit(ecn_id, role, approver, opinion, action)


@mcp.tool(
    name="change_log_write",
    description="写：登记 change_log 台账；action=提交会签 用作编制时长基线事件，不改动 ECN 状态。",
)
def _tool_log(
    ecn_id: int, action: str, from_version: str, to_version: str, operator: str
) -> dict[str, Any]:
    return change_log_write(ecn_id, action, from_version, to_version, operator)


def main() -> None:
    """stdio transport 启动点；仅在直接运行时进入，import 本模块不会启动服务。"""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
