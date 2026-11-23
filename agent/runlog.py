# -*- coding: utf-8 -*-
"""运行记录：按 .workbuddy/specs/api_spec.md 第 4 节，每个智能体每次调用记录 6 段并追加写 JSONL。

交付证据样例写在 ``docs/reports/d4_demo_run.jsonl``（append-only）。
提供 ``enabled`` 开关：selftest 反复运行时置 False，只留在内存不写文件，
避免把样例文件撑大；需要出交付证据时才置 True 追加写入。
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from base import DEFAULT_RUNLOG_PATH, AgentRunLog

# 运行记录会落地为 JSONL 交付样例，凭据类键一律掩码后再写。
# 签字人 / 操作人 / 意见等业务留痕字段不在掩码范围内：它们是「签字人真实性可核对」
# 的验收证据，必须原样保留；只有凭据类值才属于不应落盘的敏感信息。
SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "password_hash",
        "token",
        "access_token",
        "authorization",
        "secret",
        "api_key",
    }
)
MASK = "***"


def redact(value: Any) -> Any:
    """递归脱敏：命中敏感键的标量值替换为掩码，结构保持不变以便人工核对。"""
    if isinstance(value, dict):
        return {
            k: (MASK if k in SENSITIVE_KEYS and not isinstance(v, (dict, list)) else redact(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


class RunLogger:
    """收集 AgentRunLog、追加写 JSONL、并提供工具调用清单供统计。"""

    def __init__(
        self,
        path: Path | str = DEFAULT_RUNLOG_PATH,
        enabled: bool = True,
    ) -> None:
        self.path: Path = Path(path)
        self.enabled: bool = enabled
        self.records: list[dict[str, Any]] = []
        self._seq: int = 0

    def log(self, record: AgentRunLog) -> dict[str, Any]:
        """补上序号与时间戳、追加到内存；开关打开时再追加写一行 JSONL。

        落盘与内存使用同一份脱敏后的 entry，保证运行记录输出与交付样例一致，
        不会出现「屏显一套、落盘一套」的偏差。
        """
        self._seq += 1
        record.seq = self._seq
        record.ts = datetime.now().isoformat(timespec="seconds")
        entry = redact(record.to_dict())
        self.records.append(entry)
        if self.enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def tool_inventory(self) -> dict[str, int]:
        """统计本次流水线里每个 MCP 工具被真实调用的次数（供 selftest 数覆盖面）。"""
        counter: Counter[str] = Counter()
        for rec in self.records:
            for name in rec.get("tool_names", []):
                counter[name] += 1
        return dict(counter)

    def count_tool(self, name: str) -> int:
        """统计单个工具的真实调用次数。"""
        return self.tool_inventory().get(name, 0)

    @property
    def record_count(self) -> int:
        """本次流水线产生的运行记录段数。"""
        return len(self.records)
