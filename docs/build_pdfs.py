# -*- coding: utf-8 -*-
"""把本地模拟语料生成可打开的 PDF 文件。

语料仍来自 `mcp_server/corpus/docs_data.py`，不读取外部真实文档；
生成物放在 `docs/assets/pdfs/`，文件名与 doc_index.file_name 完全一致，
供 `/docs/pdf/{file_name}` 只读返回。页面上的页码标签（P12 / P12-13 等）
写在每页正文头部，PDF 物理页数与语料分块数一致。

依赖：reportlab（仅生成脚本用，非运行时依赖）。
"""
from __future__ import annotations

import sys
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp_server.corpus.docs_data import DOCUMENTS  # noqa: E402

OUT_DIR = ROOT / "docs" / "assets" / "pdfs"
FONT_FILE = Path(r"C:\Windows\Fonts\msyh.ttc")

FONT_NAME = "CN"
if FONT_FILE.exists():
    pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_FILE), subfontIndex=0))
else:
    FONT_NAME = "Helvetica"  # 非 Windows 环境降级：中文可能显示异常，但脚本仍可跑

STYLE_TITLE = ParagraphStyle(
    "title", fontName=FONT_NAME, fontSize=16, leading=22, spaceAfter=8,
)
STYLE_META = ParagraphStyle(
    "meta", fontName=FONT_NAME, fontSize=9, leading=14, textColor="#5F5E5A", spaceAfter=10,
)
STYLE_PAGE = ParagraphStyle(
    "page", fontName=FONT_NAME, fontSize=12, leading=18, spaceAfter=6,
)
STYLE_BODY = ParagraphStyle(
    "body", fontName=FONT_NAME, fontSize=10.5, leading=18, wordWrap="CJK",
)


def build() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for doc in DOCUMENTS:
        file_name = str(doc["file_name"])
        path = OUT_DIR / file_name
        story: list[object] = []
        for idx, (page, text) in enumerate(doc["pages"]):
            story.append(Paragraph(escape(file_name), STYLE_TITLE))
            story.append(
                Paragraph(
                    f"本地复现示例 PDF｜页码 {escape(str(page))}｜"
                    f"零件 {escape(str(doc.get('part_no') or ''))}｜"
                    f"版本 {escape(str(doc.get('doc_version') or ''))}",
                    STYLE_META,
                )
            )
            story.append(Paragraph(f"原文 · {escape(str(page))}", STYLE_PAGE))
            story.append(Paragraph(escape(str(text)), STYLE_BODY))
            if idx < len(doc["pages"]) - 1:
                story.append(PageBreak())
        SimpleDocTemplate(
            str(path),
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=16 * mm,
            bottomMargin=16 * mm,
            title=file_name,
            author="ECN 影响雷达 · 本地复现",
            subject="由固定模拟语料生成的示例 PDF",
        ).build(story)
        print(f"  {file_name:<34} {path.stat().st_size:>7} B · {len(doc['pages'])} 页")


if __name__ == "__main__":
    build()
