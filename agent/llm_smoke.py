# -*- coding: utf-8 -*-
"""独立真实模型调用证明：只验证 extract_chain + safe_json_invoke 是否真的走通本地 Qwen。

与 selftest_d4.py 不同：这里不跑业务链、不连 DB / MCP、不做兜底绿灯。模型服务
不可用或超时一律判 FAIL 并以非 0 退出，专门用来在视频里证明「接了 Qwen、链路通」，
而不是只看 rule_fallback 兜底绿灯。

运行：uv run python agent/llm_smoke.py
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import llm

# 固定示例 ECN 原文（本地复现用模拟数据，与真实业务无关）
DEMO_TEXT: str = (
    "本地复现用模拟数据｜DEMO-PART-001 版本 A 密封圈装配扭矩由 25N·m "
    "调整为 30N·m，需同步修订作业指导书"
)
# 仅用于 safe_json_invoke 的兜底入参；本脚本失败即判 FAIL，兜底值不参与业务
FALLBACK: dict[str, Any] = {"part_no": "RULE-FALLBACK", "keywords": []}


async def main() -> int:
    """做一次真实模型调用：成功打印 PASS 返回 0，失败打印 FAIL 返回非 0。"""
    print(
        f"[llm] model={llm.ECN_OLLAMA_MODEL} "
        f"base_url={llm.ECN_OLLAMA_BASE_URL} timeout={llm.LLM_TIMEOUT}s"
    )
    started = time.monotonic()
    parsed, mode = await llm.safe_json_invoke(
        llm.extract_chain(),
        {"ecn_text": DEMO_TEXT},
        FALLBACK,
        enabled=True,
    )
    elapsed = time.monotonic() - started
    # 模型原始输出摘要：成功时取最近一次原始文本，失败时退化为打印解析结果摘要
    raw_summary = (
        llm.LAST_RAW_OUTPUT or json.dumps(parsed, ensure_ascii=False)
    )[:200]
    print(f"[llm] elapsed={elapsed:.1f}s llm_mode={mode}")
    print(f"[llm] model_output={raw_summary}")

    # 只证明链路确实调用了模型：part_no / keywords 字段存在即可。
    # 模型把 ECN 编号误当零件号也算通过——A1 侧会用规则校正关键字段。
    ok = (
        mode == "llm"
        and isinstance(parsed, dict)
        and "part_no" in parsed
        and "keywords" in parsed
    )
    if not ok:
        reason = llm.LAST_FALLBACK_REASON.get("reason", "模型返回缺少必需字段")
        print(f"[llm] fallback reason={reason}")
        print("本机模型不可用，请用 ECN_LLM_TIMEOUT=120 重试或检查 Ollama")
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
