# -*- coding: utf-8 -*-
"""一次性把全项目 DEMO 编号替换为真实风格编号。

覆盖：Python / Vue / TS / MD / JSON / JSONL / CSV / SQL / README。
按字符串从长到短替换，保证 DEMO-PART-001-01R 这类带后缀编号正确。
运行：uv run python replace_demo_ids.py
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent

# 映射表：长串在前（避免短串先命中导致错拼）
REPLACEMENTS: list[tuple[str, str]] = [
    # ECN 编号
    ("ECN-DEMO-001", "ECN-2026-0101"),
    ("ECN-DEMO-002", "ECN-2026-0102"),
    ("ECN-DEMO-003", "ECN-2026-0103"),
    # 顶层总成
    ("DEMO-ASM-TOP", "B1-ASM-9000"),
    # 零件号（带后缀的 -01 / -01R / -02B 会自动保留后缀）
    ("DEMO-PART-001", "B1-CAL-4821"),
    ("DEMO-PART-002", "B1-DSK-2350"),
    ("DEMO-PART-003", "B1-CAP-4821"),
    # 依据文件名（含下划线旧占位变体）
    ("WI-DEMO-PART-001-A", "WI-B1-CAL-4821-A"),
    ("WI-DEMO-PART-001-B", "WI-B1-CAL-4821-B"),
    ("WI-DEMO-PART-002-B", "WI-B1-DSK-2350-B"),
    ("WI-DEMO-PART-003-A", "WI-B1-CAP-4821-A"),
    ("PC-DEMO-PART-001-A", "PC-B1-CAL-4821-A"),
    ("GL-DEMO-PART-001-A", "GL-B1-CAL-4821-A"),
    ("CN-DEMO-PART-001-A2B", "CN-B1-CAL-4821-A2B"),
    ("CN-DEMO-PART-002-SAFETY", "CN-B1-DSK-2350-SAFETY"),
    ("WI_DEMO_001", "WI-B1-CAL-4821-A"),
    ("WI_DEMO_002", "WI-B1-DSK-2350-B"),
    ("WI_DEMO_003", "WI-B1-CAP-4821-A"),
    ("PC_DEMO_001", "PC-B1-CAL-4821-A"),
    # object_ref 简写
    ("WI-DEMO-001", "WI-B1-CAL-4821-A"),
    ("WI-DEMO-002", "WI-B1-DSK-2350-B"),
    ("WI-DEMO-003", "WI-B1-CAP-4821-A"),
    ("PC-DEMO-001", "PC-B1-CAL-4821-A"),
    ("GL-DEMO-001", "GL-B1-CAL-4821-A"),
]

# 需要处理的文件后缀
EXTS = {".py", ".vue", ".ts", ".md", ".json", ".jsonl", ".csv", ".sql", ".toml"}
# 明确跳过的目录
SKIP_DIRS = {
    "node_modules", ".venv", "__pycache__", "data", ".idea", ".workbuddy",
    "histories", ".git", "dist",
}


def iter_files():
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in EXTS:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.name == "replace_demo_ids.py":
            continue
        yield path


def main() -> None:
    changed_files = 0
    total_hits = 0
    for path in iter_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        new = text
        hits = 0
        for old, replacement in REPLACEMENTS:
            count = new.count(old)
            if count:
                new = new.replace(old, replacement)
                hits += count
        if hits:
            path.write_text(new, encoding="utf-8", newline="")
            changed_files += 1
            total_hits += hits
            print(f"  {path.relative_to(ROOT)}: {hits} 处")
    print(f"完成：{changed_files} 个文件，{total_hits} 处替换")


if __name__ == "__main__":
    main()
