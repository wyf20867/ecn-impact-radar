# -*- coding: utf-8 -*-
"""D5 文档检索：经 MCP 协议调用 doc_search（真实 RAG），并提供依据原文预览。"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from sqlalchemy import select

from app import mcp_bridge
from app.constants import Code
from app.deps import CurrentUser, DbSession
from app.errors import BizError, ok
from app.models import DocIndex

# docs.py 位于 backend/app/routers/，parents[3] 即项目根；
# uvicorn --app-dir backend 启动时项目根未必在 sys.path，预览语料需要显式加入。
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# 由 docs/build_pdfs.py 从固定模拟语料生成，文件名与 doc_index.file_name 一致。
PDF_DIR = _PROJECT_ROOT / "docs" / "assets" / "pdfs"


def _pdf_path(file_name: str) -> Path | None:
    """按文件名找 PDF：生成件在根目录，真实公开文档在 real/ 子目录。"""
    name = Path(file_name).name
    for path in (PDF_DIR / name, PDF_DIR / "real" / name):
        if path.is_file():
            return path
    return None


TITLE_PREFIXES: dict[str, str] = {
    "WI-": "作业指导书",
    "PC-": "工序卡",
    "GL-": "检具清单",
    "CN-": "工艺更改说明",
    "SOP-": "通用装配 SOP",
    "QC-": "来料检验规范",
    "PFMEA-": "PFMEA 过程失效模式分析",
}


def _doc_title(file_name: str, part_no: str = "", doc_version: str = "") -> str:
    """给内部文件标识配一个用户看得懂的中文标题。"""
    doc = next((d for d in docs_data.DOCUMENTS if d["file_name"] == file_name), None)
    if doc is not None and str(doc.get("title_zh") or "").strip():
        return str(doc["title_zh"])
    for prefix, label in TITLE_PREFIXES.items():
        if file_name.startswith(prefix):
            suffix = " · ".join(x for x in (part_no, f"版本 {doc_version}" if doc_version else "") if x)
            return f"{label} · {suffix}" if suffix else label
    return file_name

from mcp_server.corpus import docs_data  # noqa: E402

router = APIRouter(tags=["文档检索"])


def _preview_url(file_name: str, page: str) -> str:
    """构造前端可直接使用的原文预览地址。"""
    return "/docs/preview?" + urlencode({"file_name": file_name, "page": page})


@router.get("/docs/candidates")
def doc_candidates(db: DbSession, current_user: CurrentUser) -> dict:
    """列出 doc_index 已登记的依据（file_name + page_no），供新增/编辑影响项模糊选择；只读。"""
    rows = db.execute(
        select(
            DocIndex.file_name, DocIndex.page_no, DocIndex.part_no, DocIndex.doc_version
        ).distinct().order_by(DocIndex.file_name)
    ).all()
    items = [
        {
            "file_name": r[0],
            "page": r[1],
            "title": _doc_title(str(r[0]), str(r[2] or ""), str(r[3] or "")),
        }
        for r in rows
        if r[0]
    ]
    return ok({"items": items})


@router.get("/docs/search")
async def search_docs(
    current_user: CurrentUser,
    q: str = Query(..., description="检索词，必填且不可为空串"),
    part_no: str = Query(default="", description="零件号过滤，默认不过滤"),
    top_k: int = Query(default=5, ge=1, le=30, description="返回条数 1..30"),
) -> dict:
    """经 MCP 协议调用 doc_search（RAG / Chroma），返回可回链命中。

    工具失败 / 超时一律报 503 并带可见原因，不降级成占位、不伪造命中。
    """
    if not q.strip():
        raise BizError(Code.INVALID_PARAM, "检索词 q 不能为空", 400)

    try:
        hits = await mcp_bridge.search_documents(q.strip(), part_no, top_k)
    except Exception as exc:  # noqa: BLE001
        raise BizError(Code.INTERNAL, f"RAG 工具不可用：{exc}", 503) from exc

    items: list[dict] = []
    for hit in hits:
        file_name = str(hit.get("file_name", "")).strip()
        page = str(hit.get("page", "")).strip()
        # 依据出处唯一口径：文件 + 页码均非空才可回链；工具层已过滤，这里再兜一道
        if not file_name or not page:
            continue
        items.append(
            {
                "title": _doc_title(
                    file_name,
                    str(hit.get("part_no") or ""),
                    str(hit.get("doc_version") or ""),
                ),
                "file_name": file_name,
                "page": page,
                "excerpt": str(hit.get("excerpt", "")),
                "score": hit.get("score", 0.0),
                "part_no": str(hit.get("part_no", "")),
                "doc_version": str(hit.get("doc_version", "")),
                "chunk_id": str(hit.get("chunk_id", "")),
                "preview_url": _preview_url(file_name, page),
            }
        )

    return ok(
        {
            "query": q,
            "part_no": part_no,
            "top_k": top_k,
            "items": items,
            "returned": len(items),
            "enabled": True,
            "source": "mcp:doc_search",
        }
    )


@router.get("/docs/pdf/{file_name}")
def get_pdf(file_name: str, current_user: CurrentUser) -> FileResponse:
    """只读返回本地示例 PDF；文件名走白名单目录，防路径穿越。"""
    name = Path(file_name).name
    if name != file_name or not name.lower().endswith(".pdf"):
        raise BizError(Code.INVALID_PARAM, "非法 PDF 文件名", 400)
    path = _pdf_path(name)
    if path is None:
        raise BizError(Code.NOT_FOUND, "未找到该 PDF 文件", 404)
    # 中文文件名不能放进 latin-1 的 filename 参数，统一用 RFC 5987 filename*
    return FileResponse(
        path,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}"},
    )


@router.get("/docs/preview")
def preview_doc(
    db: DbSession,
    current_user: CurrentUser,
    file_name: str = Query(..., description="依据文件名，必填"),
    page: str = Query(..., description="依据页码，必填"),
) -> dict:
    """按 file_name + page 返回固定模拟原文，并给出可打开的本地示例 PDF 地址。

    只读 SELECT 校验 (file_name, page_no) 在 doc_index 有登记；不写任何表。
    """
    # 精确匹配 DOCUMENTS：找不到文件 / 页码一律 404，不模糊匹配、不伪造
    doc = next(
        (d for d in docs_data.DOCUMENTS if d["file_name"] == file_name), None
    )
    text = None
    if doc is not None:
        text = next((body for pg, body in doc["pages"] if pg == page), None)
    if doc is None or text is None:
        raise BizError(
            Code.NOT_FOUND, "未找到该依据出处的原文（file_name / page 不匹配）", 404
        )

    # 只读 SELECT：确认登记并取回 chunk_id，绝不产生任何写操作
    row = db.execute(
        select(DocIndex).where(
            DocIndex.file_name == file_name, DocIndex.page_no == page
        )
    ).scalars().first()
    if row is None:
        raise BizError(Code.NOT_FOUND, "该依据出处未在 doc_index 登记", 404)

    # 生成 PDF：物理页 = 语料页序；真实公开 PDF：页码标签即物理页（P1/P2/P5...）
    pdf_page: int | None = None
    if file_name.startswith("REAL-"):
        hit_num = re.search(r"\d+", str(page))
        pdf_page = int(hit_num.group(0)) if hit_num else None
    else:
        for idx, (pg, _) in enumerate(doc["pages"], start=1):
            if pg == page:
                pdf_page = idx
                break

    return ok(
        {
            "title": _doc_title(file_name, str(doc.get("part_no") or ""), str(doc.get("doc_version") or "")),
            "file_name": file_name,
            "page": page,
            "doc_type": doc["doc_type"],
            "part_no": doc["part_no"],
            "doc_version": doc["doc_version"],
            "text": text,
            "chunk_id": row.chunk_id or "",
            "simulated": True,
            "pdf_url": f"/docs/pdf/{file_name}" if _pdf_path(file_name) is not None else None,
            "pdf_page": pdf_page,
            "pdf_kind": "真实公开案例" if file_name.startswith("REAL-") else "模拟语料生成",
            "pdf_source_url": str(doc.get("source_url") or "") or None,
            "note": "本地复现 PDF 由固定模拟语料生成，非甲方真实工艺文件；原文不落盘",
            "source": "doc_index + corpus + generated pdf",
        }
    )
