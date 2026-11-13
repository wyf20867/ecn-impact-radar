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


def _chunk_id(file_name: str, page: str, part_no: str, doc_version: str) -> str:
    """确定性 chunk_id：同一 (文件, 页, 零件, 版本) 恒定，供幂等去重与回链。"""
    raw = f"{file_name}|{page}|{part_no}|{doc_version}"
    return "chk_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _flatten() -> list[dict[str, Any]]:
    """把 DOCUMENTS 按页切成块；每块带 file_name / page / part_no / doc_version 等回链元数据。"""
    chunks: list[dict[str, Any]] = []
    for doc in docs_data.DOCUMENTS:
        for page, body in doc["pages"]:
            chunks.append(
                {
                    "chunk_id": _chunk_id(
                        doc["file_name"], page, doc["part_no"], doc["doc_version"]
                    ),
                    "file_name": doc["file_name"],
                    "page": page,
                    "part_no": doc["part_no"],
                    "doc_version": doc["doc_version"],
                    "doc_type": doc["doc_type"],
                    "has_text_layer": 1,
                    "text": body,
                }
            )
    return chunks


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


def ingest(verbose: bool = True) -> dict[str, Any]:
    """执行一次幂等入库，返回统计信息。"""
    chunks = _flatten()
    bom_rows = _count_bom_rows()  # 只读校验，快照始终只读
    col = _get_collection()

    stats: dict[str, Any] = {
        "total_chunks": len(chunks),
        "mysql_inserted": 0,
        "mysql_skipped": 0,
        "chroma_upserted": 0,
        "bom_snapshot_rows_read_only": bom_rows,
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

    if verbose:
        print(f"[ingest] 固定模拟语料 {len(chunks)} 块；doc_index 新增 "
              f"{stats['mysql_inserted']} / 跳过 {stats['mysql_skipped']}；"
              f"Chroma 覆盖写 {stats['chroma_upserted']}；"
              f"PLM BOM 快照只读 {bom_rows} 行")
    return stats


def main() -> None:
    ingest()


if __name__ == "__main__":
    main()
