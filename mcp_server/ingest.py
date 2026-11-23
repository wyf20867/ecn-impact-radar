# -*- coding: utf-8 -*-
"""D3 入库脚本：固定模拟语料按页切块，元数据写 doc_index，向量与原文写 Chroma。

幂等：以 chunk_id 去重——doc_index 侧先查已存在的 chunk_id 再只插入缺失项，
Chroma 侧按同一 chunk_id 覆盖写；重复运行不在 MySQL 产生重复元数据行。
本脚本只「只读校验」PLM BOM 导出快照的存在性与行数，绝不改写或生成该快照，
保证 PLM 导出数据只读、无写路径。
"""
from __future__ import annotations

import csv
import hashlib
from typing import Any

import chromadb
from sqlalchemy import text
from sqlalchemy.engine import Connection

# 双模式导入：既支持 `import mcp_server.ingest`，也支持脚本直接运行
try:
    from . import config
    from .corpus import docs_data
    from .embeddings import embed_batch
except ImportError:  # uv run python mcp_server/ingest.py
    import config
    from corpus import docs_data
    from embeddings import embed_batch


def _chunk_id(
    file_name: str,
    page: str,
    part_no: str,
    doc_version: str,
    chunk_size: int = 0,
    overlap: int = 0,
    chunk_index: int | None = None,
) -> str:
    """确定性 chunk_id：同一 (文件, 页, 零件, 版本, 切法) 恒定，供幂等去重与回链。

    默认参数（chunk_size<=0）时拼接串与改造前完全一致，id 不变；页内再切块时追加
    切法与块序号，区分不同切法。无论何种切法，page 始终保留原值（依据=文件+页码）。
    """
    raw = f"{file_name}|{page}|{part_no}|{doc_version}"
    if chunk_size > 0:
        raw = f"{raw}|cs={chunk_size}|ov={overlap}|i={chunk_index}"
    return "chk_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _split_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """页内定长切块；overlap 为相邻块重叠字符数，步长至少为 1 保证终止。"""
    if chunk_size <= 0 or not text:
        return [text]  # 原行为：一页一块
    safe_overlap = max(0, min(overlap, chunk_size - 1))
    step = chunk_size - safe_overlap
    pieces: list[str] = []
    start = 0
    while start < len(text):
        pieces.append(text[start : start + chunk_size])
        if start + chunk_size >= len(text):
            break
        start += step
    return pieces


def flatten_documents(
    documents: list[dict[str, Any]], chunk_size: int = 0, overlap: int = 0
) -> list[dict[str, Any]]:
    """把文档列表切成块，每块保留原 page 与 file_name 等回链元数据（纯函数、只读）。

    chunk_size<=0 时一页一块（与改造前一致）；>0 时页内再切块，每块的 page 仍是原页。
    documents 的 pages 元素既可是 tuple（内存语料）也可是 list（HTTP JSON 反序列化）。
    """
    chunks: list[dict[str, Any]] = []
    for doc in documents or []:
        file_name = str(doc.get("file_name") or "").strip()
        part_no = str(doc.get("part_no") or "")
        doc_version = str(doc.get("doc_version") or "")
        doc_type = str(doc.get("doc_type") or "")
        for page, body in doc.get("pages") or []:
            page = str(page)
            pieces = _split_text(str(body or ""), chunk_size, overlap)
            for idx, piece in enumerate(pieces):
                chunks.append(
                    {
                        "chunk_id": _chunk_id(
                            file_name, page, part_no, doc_version, chunk_size, overlap, idx
                        ),
                        "file_name": file_name,
                        "page": page,
                        "part_no": part_no,
                        "doc_version": doc_version,
                        "doc_type": doc_type,
                        "has_text_layer": 1,
                        "text": piece,
                    }
                )
    return chunks


def _flatten() -> list[dict[str, Any]]:
    """兼容旧调用：用默认切法（一页一块）展开固定语料，chunk_id 与改造前一致。"""
    return flatten_documents(docs_data.DOCUMENTS)


def _existing_chunk_ids(conn: Connection) -> set[str]:
    """取出 doc_index 中已登记的 chunk_id，作为 MySQL 侧去重依据。"""
    rows = conn.execute(
        text("SELECT chunk_id FROM doc_index WHERE chunk_id IS NOT NULL")
    ).fetchall()
    return {str(r[0]) for r in rows}


def _get_collection() -> Any:
    """打开（必要时惰性创建）本地向量集合。

    显式传入 embedding_function=None 禁用 Chroma 内置 embedding function；
    所有向量由 embeddings.py 计算后显式传入 add / query，不触发任何模型下载。
    """
    config.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    return client.get_or_create_collection(
        name=config.COLLECTION_NAME, embedding_function=None
    )


def _count_bom_rows() -> int:
    """只读校验 PLM BOM 导出快照：仅统计行数，不写入、不改写该 CSV。"""
    with config.BOM_SNAPSHOT.open("r", encoding="utf-8-sig", newline="") as f:
        return len(list(csv.DictReader(f)))


def ingest_chunks(chunks: list[dict[str, Any]], verbose: bool = False) -> dict[str, Any]:
    """把给定的块写入 doc_index + Chroma（幂等）；供固定语料与在线入库共用。"""
    col = _get_collection()
    stats: dict[str, Any] = {
        "total_chunks": len(chunks),
        "mysql_inserted": 0,
        "mysql_skipped": 0,
        "chroma_upserted": 0,
    }

    # MySQL 元数据：应用层按 chunk_id 去重后只插入缺失行（doc_index 无 chunk_id 唯一键）
    with config.get_engine().begin() as conn:
        existing = _existing_chunk_ids(conn)
        new_chunks = [c for c in chunks if c["chunk_id"] not in existing]
        stats["mysql_skipped"] = len(chunks) - len(new_chunks)
        for c in new_chunks:
            conn.execute(
                text(
                    "INSERT INTO doc_index "
                    "(doc_type, file_name, page_no, part_no, doc_version, chunk_id, has_text_layer) "
                    "VALUES "
                    "(:doc_type, :file_name, :page, :part_no, :doc_version, :chunk_id, :has_text_layer)"
                ),
                {
                    "doc_type": c["doc_type"],
                    "file_name": c["file_name"],
                    "page": c["page"],
                    "part_no": c["part_no"],
                    "doc_version": c["doc_version"],
                    "chunk_id": c["chunk_id"],
                    "has_text_layer": c["has_text_layer"],
                },
            )
            stats["mysql_inserted"] += 1

    # Chroma：按 chunk_id 覆盖写（同 id 不新增行，重复运行保持幂等）
    if chunks:
        col.upsert(
            ids=[c["chunk_id"] for c in chunks],
            embeddings=embed_batch([c["text"] for c in chunks]),
            documents=[c["text"] for c in chunks],
            metadatas=[
                {
                    "file_name": c["file_name"],
                    "page": c["page"],
                    "part_no": c["part_no"],
                    "doc_version": c["doc_version"],
                    "doc_type": c["doc_type"],
                    "chunk_id": c["chunk_id"],
                    "has_text_layer": c["has_text_layer"],
                }
                for c in chunks
            ],
        )
        stats["chroma_upserted"] = len(chunks)
    return stats


def ingest(verbose: bool = True) -> dict[str, Any]:
    """执行一次固定语料幂等入库，返回统计信息（含 BOM 快照只读行数）。"""
    chunks = _flatten()
    bom_rows = _count_bom_rows()  # 只读校验，快照始终只读
    stats = ingest_chunks(chunks, verbose=False)
    stats["bom_snapshot_rows_read_only"] = bom_rows
    if verbose:
        print(f"[ingest] 固定模拟语料 {len(chunks)} 块；doc_index 新增 "
              f"{stats['mysql_inserted']} / 跳过 {stats['mysql_skipped']}；"
              f"Chroma 覆盖写 {stats['chroma_upserted']}；"
              f"PLM BOM 快照只读 {bom_rows} 行")
    return stats


def delete_document(file_name: str) -> dict[str, Any]:
    """按 file_name 清理 doc_index 元数据与 Chroma 向量；只删行、不改表结构。"""
    with config.get_engine().begin() as conn:
        rows = conn.execute(
            text("SELECT chunk_id FROM doc_index WHERE file_name = :f"),
            {"f": file_name},
        ).fetchall()
        ids = [str(r[0]) for r in rows if r[0]]
        conn.execute(
            text("DELETE FROM doc_index WHERE file_name = :f"), {"f": file_name}
        )
    if ids:
        _get_collection().delete(ids=ids)
    return {"deleted": len(ids), "chunk_ids": ids}


def main() -> None:
    ingest()


if __name__ == "__main__":
    main()
