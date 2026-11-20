# -*- coding: utf-8 -*-
"""轻量知识图谱（项目二能力项，只读，不新增业务表 / MCP 工具）。

从两个既有的只读源在内存中构建「零件—装配—文档」实体关系图：
- PLM BOM 导出快照 ``bom_snapshot.csv``：零件之间的装配关系（parent ↔ child）；
- 工艺文档语料 ``docs_data.DOCUMENTS``：零件与文档的实例关系（part_no → 文件 + 页码）。

设计边界（红线）：
- 只读：每次构建仅 open("r") 读 CSV、读取内存常量，绝不写任何文件与数据库；
- 不新增业务表、不新增 MCP 工具、不改工具签名——本模块只被 ``server._doc_search``
  内部调用，作为召回不足时的补充来源，对外仍是一套 5 工具；
- 不下载模型、不引外部图数据库：纯 Python dict 邻接表，离线确定性，可复现；
- 不替代依据校验：图谱命中的文档仍须经 ``_linkable`` 用 chunk_id 回链 doc_index，
  file + page 口径不变，不伪造出处。

价值：把「零件 A 关联哪些作业指导书 / 工序卡 / 检具 / 更改说明」显式建模，
在向量检索命中不足时提供确定性的关联文档召回，服务验收主指标「召回率」。
"""
from __future__ import annotations

import csv
from collections import defaultdict
from typing import Any

# 双模式导入：既支持 `import mcp_server.kg`，也支持脚本直接运行
try:
    from . import config
    from .corpus import docs_data
except ImportError:  # uv run python mcp_server/kg.py
    import config
    from corpus import docs_data


def build_graph() -> dict[str, Any]:
    """在内存中构建实体关系图并返回。

    返回结构：
    - ``assembly``: dict[零件, set[相邻零件]]（双向装配边）；
    - ``documents``: dict[零件, list[文档实例]]（文档实例含 file_name/page/doc_type/version）；
    - ``nodes`` / ``edges``: 便于自测观察的计数与明细。

    不写任何文件；不读 MySQL 业务表；仅依赖本地只读快照与内存语料常量。
    """
    assembly: dict[str, set[str]] = defaultdict(set)
    with config.BOM_SNAPSHOT.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            parent = str(row["parent_part_no"]).strip()
            child = str(row["child_part_no"]).strip()
            if parent and child:
                assembly[parent].add(child)
                assembly[child].add(parent)

    documents: dict[str, list[dict[str, str]]] = defaultdict(list)
    for doc in docs_data.DOCUMENTS:
        part_no = str(doc.get("part_no") or "").strip()
        file_name = str(doc.get("file_name") or "").strip()
        doc_type = str(doc.get("doc_type") or "").strip()
        version = str(doc.get("doc_version") or "").strip()
        if not part_no or not file_name:
            continue
        # 一份文档的每一页建一个文档实例节点，页即回链依据，不伪造
        for page, _text in doc.get("pages", []):
            documents[part_no].append(
                {
                    "file_name": file_name,
                    "page": str(page).strip(),
                    "doc_type": doc_type,
                    "doc_version": version,
                }
            )

    edge_count = sum(len(v) for v in assembly.values()) // 2 + sum(
        len(v) for v in documents.values()
    )
    return {
        "assembly": dict(assembly),
        "documents": dict(documents),
        "stats": {
            "part_nodes": len(assembly),
            "parts_with_docs": len(documents),
            "doc_instances": sum(len(v) for v in documents.values()),
            "edges": edge_count,
        },
    }


def related_parts(graph: dict[str, Any], part_no: str, depth: int = 1) -> list[str]:
    """按装配关系取邻域零件（双向、按层展开），用于扩展文档召回的零件范围。

    纯读图，不写库。depth 下限 1、上限 3，避免全图遍历（与工具 1 的召回优先口径一致）。
    """
    adj = graph["assembly"]
    eff = max(1, min(int(depth or 1), 3))
    visited: dict[str, int] = {part_no: 0}
    frontier = [part_no]
    for d in range(1, eff + 1):
        nxt: list[str] = []
        for node in frontier:
            for nb in adj.get(node, ()):
                if nb not in visited:
                    visited[nb] = d
                    nxt.append(nb)
        frontier = nxt
    return [p for p, layer in visited.items() if layer > 0]


def related_documents(
    graph: dict[str, Any], part_no: str, *, include_neighbors: bool = True, depth: int = 1
) -> list[dict[str, str]]:
    """取零件（可选含装配邻居）关联的文档实例，作为文档检索的补充召回来源。

    返回项的 file_name / page 均来自语料常量，非空、可回链；是否最终入选仍由调用方
    的 chunk_id 可回链校验决定。顺序确定（先本零件、再按邻域层序），保证可复现。
    """
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    parts = [part_no]
    if include_neighbors:
        parts += related_parts(graph, part_no, depth)
    docs = graph["documents"]
    for p in parts:
        for d in docs.get(p, []):
            key = (d["file_name"], d["page"])
            if key not in seen:
                seen.add(key)
                out.append(d)
    return out
