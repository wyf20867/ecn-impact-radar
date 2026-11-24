# -*- coding: utf-8 -*-
"""D5 文档检索：经 MCP 协议调用 doc_search（真实 RAG），并提供依据原文预览。"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlencode

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import mcp_bridge
from app.constants import Code
from app.deps import CurrentUser, DbSession
from app.errors import BizError, ok
from app.models import DocIndex
from app.routers.auth import AdminUser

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

from mcp_server import ingest, rag_strategies  # noqa: E402
from mcp_server.corpus import docs_data  # noqa: E402

router = APIRouter(tags=["文档检索"])


# 项目二新增端点的 Pydantic V2 入参模型；默认关闭策略时均不改变既有行为。
class StrategiesIn(BaseModel):
    """PUT /docs/strategies 入参：启用哪些策略（非法 id 由策略模块忽略）。"""

    enabled: list[str] = Field(default_factory=list, description="启用的策略 id 列表")


class ChatIn(BaseModel):
    """POST /docs/chat 入参：多轮对话辅助（答案只由已检索依据拼装）。"""

    q: str = Field(..., min_length=1, description="本轮用户问题，必填")
    history: list[dict[str, Any]] = Field(
        default_factory=list, description="历史消息，仅作上下文语义提示"
    )
    template: Literal["engineer", "audit", "custom"] = Field(
        default="engineer",
        description="engineer 简洁 / audit 详细带依据编号 / custom 自定义模板",
    )
    template_text: str | None = Field(
        default=None,
        max_length=2000,
        description="custom 模板正文，含 {query}/{citations} 占位符；为空回退 engineer",
    )
    top_k: int = Field(default=5, ge=1, le=30, description="检索条数 1..30")


class ChatCompareIn(ChatIn):
    """POST /docs/chat-compare 入参：template 字段仅为复用 ChatIn，对比固定用 engineer/audit。

    template_text 非空时用于 engineer 侧（便于「自定义 vs audit」对比），audit 侧仍为内置。
    """


class IngestIn(BaseModel):
    """POST /docs/ingest 入参：在线入库文档列表（结构与语料 DOCUMENTS 一致）。"""

    documents: list[dict[str, Any]] = Field(
        ..., description="每项含 file_name / pages，可选 doc_type / part_no / doc_version"
    )
    chunk_size: int = Field(default=0, ge=0, description="0=一页一块；>0 页内切块")
    overlap: int = Field(default=0, ge=0, description="页内切块重叠字符数")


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
        raise BizError(Code.INTERNAL, mcp_bridge.friendly_mcp_error(exc), 503) from exc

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


# ===========================================================================
# 项目二·RAG 验收改造新增端点（策略 A/B、切块预览、检索增强对话、在线入库）
# 全部沿用统一 {code,msg,data} 外壳；写操作仅管理员可用，且不建表、不 ALTER。
# ===========================================================================
# 文件上传解析：纯预览，不写任何表、不写 Chroma、不入库。
_UPLOAD_FORMATS: tuple[str, ...] = (".txt", ".md", ".json")
_UPLOAD_MAX_BYTES: int = 2 * 1024 * 1024  # 2MB 上限
_UPLOAD_DOC_TYPE: dict[str, str] = {
    ".txt": "TEXT", ".md": "MARKDOWN", ".json": "JSON"
}
_UPLOAD_PREVIEW_CHARS: int = 120
_NO_HIT_ANSWER: str = "未检索到可回链的依据，本次不作推断。"
_TEMPLATE_TEXT_MAX: int = 2000

# 页标记：--- P1 --- / ## P1 / 【P1】 / 第1页 / Page 1（确定性离线识别）
_PAGE_MARKERS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*-{3,}\s*(?:page\s*)?([A-Za-z0-9][A-Za-z0-9\-]*)\s*-{3,}\s*$", re.I),
    re.compile(r"^\s*#+\s*(?:page\s*)?([A-Za-z0-9][A-Za-z0-9\-]*)\s*$", re.I),
    re.compile(r"^\s*【\s*([A-Za-z0-9][A-Za-z0-9\-]*)\s*】\s*$"),
    re.compile(r"^\s*第\s*(\d+)\s*页\s*$"),
    re.compile(r"^\s*page\s+(\d+)\s*$", re.I),
)


def _page_marker(line: str) -> str | None:
    """识别一行是否为页标记，返回原始标记文本；非标记返回 None。"""
    for pattern in _PAGE_MARKERS:
        match = pattern.match(line)
        if match is not None:
            return str(match.group(1)).strip()
    return None


def _normalize_page_label(raw: str) -> str:
    """页标记归一：纯数字补 P 前缀，已有 P 前缀保留，其余原样。"""
    label = str(raw).strip()
    if label.isdigit():
        return f"P{label}"
    return label


def _split_upload_pages(text: str) -> list[dict[str, str]]:
    """按页标记切页；无页标记时按空行切页，逐页保留可读页码（P1/P2...）。"""
    lines = text.splitlines()
    marked = [
        (idx, marker)
        for idx, line in enumerate(lines)
        if (marker := _page_marker(line)) is not None
    ]
    if marked:
        pages: list[dict[str, str]] = []
        head = "\n".join(lines[: marked[0][0]]).strip()
        if head:
            pages.append({"page": "P1", "text": head})
        for pos, (line_idx, marker) in enumerate(marked):
            end = marked[pos + 1][0] if pos + 1 < len(marked) else len(lines)
            body = "\n".join(lines[line_idx + 1 : end]).strip()
            if body:
                pages.append({"page": _normalize_page_label(marker), "text": body})
        return pages or [{"page": "P1", "text": text.strip()}]
    blocks = [block.strip() for block in re.split(r"\n[ \t]*\n+", text) if block.strip()]
    return [
        {"page": f"P{idx}", "text": block}
        for idx, block in enumerate(blocks, start=1)
    ] or [{"page": "P1", "text": text.strip()}]


def _parse_upload_content(file_name: str, raw: bytes) -> tuple[str, list[dict[str, str]]]:
    """UTF-8 解码并按扩展名解析；JSON 优先采用其 pages / text 结构。返回 (doc_type, pages)。"""
    ext = Path(file_name).suffix.lower()
    try:
        text = raw.decode("utf-8").lstrip("\ufeff")
    except UnicodeDecodeError as exc:
        raise BizError(
            Code.INVALID_PARAM, "文件内容不是合法 UTF-8 编码，无法解析", 400
        ) from exc
    if not text.strip():
        raise BizError(Code.INVALID_PARAM, "文件为空或仅含空白字符，无法解析", 400)

    if ext == ".json":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise BizError(
                Code.INVALID_PARAM, f"JSON 格式非法，无法解析：{exc.msg}", 400
            ) from exc
        if isinstance(payload, dict) and isinstance(payload.get("pages"), list):
            pages: list[dict[str, str]] = []
            for item in payload["pages"]:
                if isinstance(item, dict):
                    page = str(item.get("page") or f"P{len(pages) + 1}").strip()
                    body = str(item.get("text") or "").strip()
                elif isinstance(item, (list, tuple)) and len(item) == 2:
                    page, body = str(item[0]).strip(), str(item[1]).strip()
                else:
                    continue
                if body:
                    pages.append({"page": page or f"P{len(pages) + 1}", "text": body})
            if pages:
                return _UPLOAD_DOC_TYPE[ext], pages
        if isinstance(payload, dict) and isinstance(payload.get("text"), str):
            text = payload["text"]
        else:
            text = json.dumps(payload, ensure_ascii=False, indent=2)

    return _UPLOAD_DOC_TYPE[ext], _split_upload_pages(text)


def _history_hint(history: list[dict[str, Any]]) -> str:
    """把最近几轮的用户提问拼成语义提示；仅用于二次检索，不假装记住未检索内容。"""
    parts: list[str] = []
    for msg in history[-6:]:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "")
        if role and role not in ("user", "用户"):
            continue  # 只取用户侧，避免把模型旧答复当成事实
        content = str(msg.get("content") or msg.get("q") or "").strip()
        if content:
            parts.append(content)
    return " ".join(parts[-3:])


def _citations_from_hits(hits: list[dict[str, Any]]) -> list[dict[str, str]]:
    """命中转引用：file_name + page 均非空才收，保证每条都能点回原文。"""
    citations: list[dict[str, str]] = []
    for hit in hits:
        file_name = str(hit.get("file_name") or "").strip()
        page = str(hit.get("page") or "").strip()
        if not file_name or not page:
            continue
        citations.append(
            {
                "title": _doc_title(
                    file_name,
                    str(hit.get("part_no") or ""),
                    str(hit.get("doc_version") or ""),
                ),
                "file_name": file_name,
                "page": page,
                "preview_url": _preview_url(file_name, page),
                "excerpt": str(hit.get("excerpt") or ""),
            }
        )
    return citations


def _citations_text(citations: list[dict[str, str]]) -> str:
    """把引用拼成编号列表文本，供 custom 模板的 {citations} 占位符替换。"""
    return "\n".join(
        f"[{idx}] {c['title']}（{c['file_name']} #{c['page']}）"
        f"{c['preview_url']}\n    {c['excerpt']}"
        for idx, c in enumerate(citations, start=1)
    )


def _render_answer(
    template: str,
    query: str,
    citations: list[dict[str, str]],
    template_text: str | None = None,
) -> str:
    """确定性模板：只引用已检索依据，不编造结论。engineer/audit/custom 三种结构。

    custom 用 str.replace 而非 str.format 替换占位符，避免模板里其它花括号触发异常；
    template_text 为空时回退 engineer，保证与既有行为一致。
    """
    if not citations:
        return "未检索到可回链的依据（file_name + page 均非空），本次不作推断。"
    if template == "custom":
        custom = str(template_text or "").strip()
        if not custom:
            return _render_answer("engineer", query, citations)
        return custom.replace("{query}", query).replace(
            "{citations}", _citations_text(citations)
        )
    lines: list[str] = []
    if template == "audit":
        # 审计模式：逐条编号 + 出处 + 预览 + 全文摘录，便于会签留痕回溯。
        lines.append(f"[审计模式] 问题：{query}")
        lines.append(
            f"以下 {len(citations)} 条依据均来自本次检索命中，逐条可回链（编号用于审计留痕）："
        )
        for idx, c in enumerate(citations, start=1):
            lines.append(f"【依据{idx}】{c['title']}")
            lines.append(
                f"  出处：{c['file_name']} 第 {c['page']} 页；预览：{c['preview_url']}"
            )
            lines.append(f"  原文摘录：{c['excerpt']}")
        lines.append(
            "口径说明：本回答仅由上述已检索命中拼装，未检索到的内容不推断；"
            "依据以 file_name + page 唯一定位。"
        )
    else:
        # 工程模式：精简条目 + 截断摘录，便于快速定位。
        lines.append(f"根据检索到的 {len(citations)} 条依据回答「{query}」：")
        for c in citations:
            excerpt = c["excerpt"][:80] + ("…" if len(c["excerpt"]) > 80 else "")
            lines.append(f"- {c['title']}（{c['file_name']} #{c['page']}）：{excerpt}")
        lines.append("以上均来自已检索依据，未检索到的内容不作推断。")
    return "\n".join(lines)


async def _retrieve_chat_hits(
    query: str, history: list[dict[str, Any]], top_k: int
) -> list[dict[str, Any]]:
    """chat / chat-stream 共用：本轮检索 + 历史只作一次补充检索，按 chunk_id 去重。

    历史内容只用于补充检索词，不把模型旧答复当成事实；命中仍经 MCP 真实检索，
    工具失败 / 超时抛出 503 并带原因，绝不伪造命中。
    """
    try:
        hits = await mcp_bridge.search_documents(query, "", top_k)
        hint = _history_hint(history)
        if hint:
            extra = await mcp_bridge.search_documents(f"{query} {hint}", "", top_k)
            seen = {str(h.get("chunk_id") or "") for h in hits}
            for hit in extra:
                cid = str(hit.get("chunk_id") or "")
                if cid and cid not in seen:
                    hits.append(hit)
                    seen.add(cid)
    except Exception as exc:  # noqa: BLE001
        raise BizError(Code.INTERNAL, mcp_bridge.friendly_mcp_error(exc), 503) from exc
    return hits


@router.get("/docs/strategies")
def get_strategies(current_user: CurrentUser) -> dict:
    """列出可选策略与当前启用状态；只读，登录即可。"""
    pipeline = rag_strategies.describe_pipeline()
    return ok(
        {
            "available": [
                {"id": s["id"], "label": s["label"], "desc": s["desc"]}
                for s in rag_strategies.STRATEGIES
            ],
            "enabled": pipeline["enabled"],
            "modules": pipeline["modules"],
        }
    )


@router.put("/docs/strategies")
def put_strategies(body: StrategiesIn, admin: AdminUser) -> dict:
    """进程内切换策略供前端 A/B 对比；不持久化到业务库、不建表。"""
    valid = {s["id"] for s in rag_strategies.STRATEGIES}
    ignored = list(dict.fromkeys(x for x in body.enabled if x not in valid))
    actual = rag_strategies.set_enabled(body.enabled)
    message = f"已生效策略 {actual}（进程内生效，重启后按 ECN_RAG_STRATEGIES 恢复）"
    if ignored:
        message += f"；已忽略非法 id：{ignored}"
    return ok({"enabled": actual, "message": message})


@router.get("/docs/ab-compare")
async def ab_compare(
    current_user: CurrentUser,
    q: str = Query(..., description="同一 query 关闭/开启策略各检索一次"),
    part_no: str = Query(default="", description="零件号过滤，默认不过滤"),
    top_k: int = Query(default=5, ge=1, le=30, description="返回条数 1..30"),
) -> dict:
    """A/B 对比：先关闭策略记录 before，再开启记录 after，finally 恢复原状态。"""
    query = q.strip()
    if not query:
        raise BizError(Code.INVALID_PARAM, "检索词 q 不能为空", 400)
    original = rag_strategies.get_enabled()
    before_hits: list[dict[str, Any]] = []
    after_hits: list[dict[str, Any]] = []
    try:
        rag_strategies.set_enabled([])
        before_hits = await mcp_bridge.search_documents(query, part_no, top_k)
        rag_strategies.set_enabled(original)
        after_hits = await mcp_bridge.search_documents(query, part_no, top_k)
    except Exception as exc:  # noqa: BLE001
        # 断连 / 超时给出可操作提示，不把失败说成成功、不外泄堆栈
        raise BizError(Code.INTERNAL, mcp_bridge.friendly_mcp_error(exc), 503) from exc
    finally:
        rag_strategies.set_enabled(original)  # 任何异常都不污染后续请求

    def _shape(hits: list[dict[str, Any]]) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for hit in hits:
            citation = next(iter(_citations_from_hits([hit])), None)
            if citation is None:
                continue
            items.append(
                {
                    **citation,
                    "score": hit.get("score", 0.0),
                }
            )
        # 回答级对比：用默认 engineer 模板把本轮 citations 拼成答案，字段其余不变。
        return {
            "items": items,
            "returned": len(items),
            "answer": _render_answer("engineer", query, items),
        }

    return ok(
        {
            "query": query,
            "before": _shape(before_hits),
            "after": _shape(after_hits),
            "enabled": original,
            "note": (
                "同一 query 关闭/开启策略各检索一次；开关经运行期状态同步 MCP 子进程，"
                "try/finally 保证恢复原状态；对比的是检索策略对召回与回答的影响"
                "（answer 由默认 engineer 模板按各自 citations 拼装）。"
            ),
        }
    )


@router.get("/docs/chunks-preview")
def chunks_preview(
    current_user: CurrentUser,
    file_name: str = Query(..., description="语料文件名，需在 DOCUMENTS 中存在"),
    chunk_size: int = Query(default=0, ge=0, description="0=按原一页一块；>0 页内切块"),
    overlap: int = Query(default=0, ge=0, description="页内切块重叠字符数"),
) -> dict:
    """只读预览切块结果：从内存 DOCUMENTS 切块，不写库、不写 Chroma。"""
    doc = next((d for d in docs_data.DOCUMENTS if d["file_name"] == file_name), None)
    if doc is None:
        raise BizError(Code.NOT_FOUND, "语料中不存在该 file_name", 404)
    chunks = ingest.flatten_documents([doc], chunk_size, overlap)
    items: list[dict[str, Any]] = []
    for idx, chunk in enumerate(chunks):
        text = str(chunk.get("text") or "")
        items.append(
            {
                "idx": idx,
                "page": chunk["page"],  # 切块后仍保留原页码，依据口径不变
                "text_len": len(text),
                "preview": text[:120],
            }
        )
    return ok(
        {
            "file_name": file_name,
            "chunk_size": chunk_size,
            "overlap": overlap,
            "chunks": items,
            "supported_formats": [
                "内存内联文本（mcp_server.corpus.docs_data.DOCUMENTS）",
                "PDF（docs/assets/pdfs 生成件与公开件，只读预览）",
            ],
            "note": "chunk_size<=0 表示按原「一页一块」行为；页内再切块时每块保留原 page（依据=文件+页码）",
        }
    )


@router.post("/docs/chat")
async def chat(body: ChatIn, current_user: CurrentUser) -> dict:
    """多轮对话辅助：经 MCP 检索后用确定性模板拼答案，history 仅作二次检索提示。"""
    query = body.q.strip()
    if not query:
        raise BizError(Code.INVALID_PARAM, "问题 q 不能为空", 400)
    hits = await _retrieve_chat_hits(query, body.history, body.top_k)

    citations = _citations_from_hits(hits)[: body.top_k]
    return ok(
        {
            "answer": _render_answer(body.template, query, citations, body.template_text),
            "citations": citations,
            "template": body.template,
            "query": query,
            "mode": "rag_grounded",
        }
    )


@router.post("/docs/upload")
async def upload_document(current_user: CurrentUser, file: UploadFile = File(...)) -> dict:
    """上传解析预览：multipart 字段名 file，仅解析字节返回 pages 预览，不写任何表 / 库。

    扩展名白名单 .txt/.md/.json；空文件、超 2MB、不支持格式分别给出可读 1003 错误。
    解析只做 UTF-8 解码 + 页标记/空行切页，结果不入库；纳入检索须管理员另走 /docs/ingest。
    """
    file_name = Path(file.filename or "").name.strip()
    if not file_name:
        raise BizError(Code.INVALID_PARAM, "上传文件名为空", 400)
    ext = Path(file_name).suffix.lower()
    if ext not in _UPLOAD_FORMATS:
        raise BizError(
            Code.INVALID_PARAM,
            f"不支持的文件格式 {ext or '(无扩展名)'}；仅支持 {', '.join(_UPLOAD_FORMATS)}",
            400,
        )
    raw = await file.read(_UPLOAD_MAX_BYTES + 1)
    if len(raw) > _UPLOAD_MAX_BYTES:
        raise BizError(Code.INVALID_PARAM, "文件超过 2MB 上限，请压缩后再上传", 400)
    if not raw:
        raise BizError(Code.INVALID_PARAM, "文件为空，没有可解析的内容", 400)
    doc_type, pages = _parse_upload_content(file_name, raw)
    preview_text = "\n".join(page["text"] for page in pages)
    return ok(
        {
            "file_name": file_name,
            "size_bytes": len(raw),
            "supported_formats": list(_UPLOAD_FORMATS),
            "doc_type": doc_type,
            "pages": pages,
            "preview": preview_text[:_UPLOAD_PREVIEW_CHARS],
            "accepted": True,
            "note": "仅解析预览，未入库；如需纳入检索由管理员走 /docs/ingest",
        }
    )


@router.post("/docs/chat-stream")
async def chat_stream(body: ChatIn, current_user: CurrentUser) -> StreamingResponse:
    """SSE 流式 chat：先经 MCP 检索拿 citations，再按字符分片逐段输出 answer。

    事件顺序：多个 {"delta":"字"} → {"event":"citations","citations":[...]} → [DONE]。
    无命中时如实输出固定提示，不编造依据；原 /docs/chat 一次性返回保留作兜底。
    """
    query = body.q.strip()
    if not query:
        raise BizError(Code.INVALID_PARAM, "问题 q 不能为空", 400)
    hits = await _retrieve_chat_hits(query, body.history, body.top_k)
    citations = _citations_from_hits(hits)[: body.top_k]
    answer = (
        _render_answer(body.template, query, citations, body.template_text)
        if citations
        else _NO_HIT_ANSWER
    )

    def _event(payload: dict[str, Any]) -> str:
        return "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"

    async def _stream() -> Any:
        """每片 1-3 字模拟逐字输出；全部来自上面已拼好的 answer，不额外推断。"""
        for start in range(0, len(answer), 2):
            yield _event({"delta": answer[start : start + 2]})
        yield _event({"event": "citations", "citations": citations})
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/docs/chat-compare")
async def chat_compare(body: ChatCompareIn, current_user: CurrentUser) -> dict:
    """双模板并列对比：同一 query 只检索一次，engineer / audit 共用同一批 citations。"""
    query = body.q.strip()
    if not query:
        raise BizError(Code.INVALID_PARAM, "问题 q 不能为空", 400)
    hint = _history_hint(body.history)
    search_query = f"{query} {hint}".strip() if hint else query
    try:
        hits = await mcp_bridge.search_documents(search_query, "", body.top_k)
    except Exception as exc:  # noqa: BLE001
        raise BizError(Code.INTERNAL, mcp_bridge.friendly_mcp_error(exc), 503) from exc

    engineer_citations = _citations_from_hits(hits)[: body.top_k]
    audit_citations = _citations_from_hits(hits)[: body.top_k]
    custom = str(body.template_text or "").strip()
    engineer_answer = _render_answer(
        "custom" if custom else "engineer", query, engineer_citations, custom
    )
    audit_answer = _render_answer("audit", query, audit_citations)
    note = "同一 query 只检索一次，两模板共用同一批 citations（保证可比）"
    if custom:
        note += "；template_text 非空时用于 engineer 侧，audit 仍为内置模板"
    return ok(
        {
            "query": query,
            "engineer": {"answer": engineer_answer, "citations": engineer_citations},
            "audit": {"answer": audit_answer, "citations": audit_citations},
            "same_citations": json.dumps(
                engineer_citations, ensure_ascii=False, sort_keys=True
            )
            == json.dumps(audit_citations, ensure_ascii=False, sort_keys=True),
            "note": note,
        }
    )


@router.post("/docs/ingest")
def ingest_documents(body: IngestIn, admin: AdminUser) -> dict:
    """管理员在线入库：写 doc_index + Chroma，块 id 含切法，依据页号保留。"""
    for doc in body.documents:
        if not str(doc.get("file_name") or "").strip() or not isinstance(
            doc.get("pages"), list
        ):
            raise BizError(
                Code.INVALID_PARAM, "documents 每项需含 file_name 与 pages 列表", 400
            )
    chunks = ingest.flatten_documents(body.documents, body.chunk_size, body.overlap)
    stats = ingest.ingest_chunks(chunks, verbose=False)
    return ok(
        {
            "ingested": stats["mysql_inserted"],
            "chunks": len(chunks),
            "message": (
                f"doc_index 新增 {stats['mysql_inserted']} / 跳过 {stats['mysql_skipped']}；"
                f"Chroma 覆盖写 {stats['chroma_upserted']}"
            ),
        }
    )


@router.delete("/docs/ingest/{file_name}")
def delete_ingested(file_name: str, admin: AdminUser) -> dict:
    """管理员清理在线入库文档：只删该文件的 doc_index 行与 Chroma 向量，不改表结构。"""
    if any(d["file_name"] == file_name for d in docs_data.DOCUMENTS):
        raise BizError(Code.INVALID_PARAM, "内置固定语料不允许通过此接口删除", 400)
    result = ingest.delete_document(file_name)
    return ok(
        {
            "deleted": result["deleted"],
            "message": f"已清理 {file_name} 的 {result['deleted']} 个块（doc_index 行 + Chroma 向量）",
        }
    )
