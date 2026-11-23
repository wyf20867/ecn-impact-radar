# -*- coding: utf-8 -*-
"""确定性意图路由（项目三·Router + Skill 的确定性实现）。

最高红线：**模型只做抽取与解释，绝不自主选工具 / 选路径**。
本模块是纯 Python 关键词规则，不调用 LLM、不联网、不改 MCP 工具签名：
- ``route(text)`` 把输入分流到 ROUTINE / MISS_SCAN / VERSION_CHANGE 三种执行模式；
- ``decide(text, mode)`` 支持前端强制指定模式（auto 时等价于 route）；
- 分流结果只用于 A1–A5 的"检索侧重提示 / 前端展示 / runlog 决策留痕"，
  业务链、闸门、安全件质量签、人工发布红线完全不变。

工具建议 ``tools`` 只能是既有 5 个 MCP 工具名的子集，本模块不新增工具。
"""
from __future__ import annotations

from typing import Any

# 三种执行模式（常量集中定义，避免各处硬编码字符串分叉）
MODE_ROUTINE: str = "ROUTINE"                # 常规 ECN 核对
MODE_MISS_SCAN: str = "MISS_SCAN"            # 漏项排查
MODE_VERSION_CHANGE: str = "VERSION_CHANGE"  # 换版核对
DEFAULT_MODE: str = MODE_ROUTINE

ALL_MODES: tuple[str, ...] = (
    MODE_ROUTINE,
    MODE_MISS_SCAN,
    MODE_VERSION_CHANGE,
)

# 既有 5 个 MCP 工具名：工具建议只能取这里的子集（红线：不新增工具）
ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "bom_neighborhood_query",
        "doc_search",
        "impact_item_write",
        "signoff_submit",
        "change_log_write",
    }
)

MODE_LABELS: dict[str, str] = {
    MODE_ROUTINE: "常规 ECN 核对",
    MODE_MISS_SCAN: "漏项排查",
    MODE_VERSION_CHANGE: "换版核对",
}

# 建议工具：体现不同模式的召回侧重，但只是"建议"，真正调用仍由 A1–A5 的规则决定
MODE_TOOLS: dict[str, list[str]] = {
    MODE_ROUTINE: [
        "bom_neighborhood_query",
        "doc_search",
        "impact_item_write",
        "signoff_submit",
        "change_log_write",
    ],
    # 漏项排查：更依赖 doc_search 多意图检索补齐 file+page，其次 BOM 邻域补列
    MODE_MISS_SCAN: ["doc_search", "bom_neighborhood_query", "impact_item_write"],
    # 换版核对：更依赖 bom_neighborhood_query 的换版邻域，再检索换版后作业指导书
    MODE_VERSION_CHANGE: [
        "bom_neighborhood_query",
        "doc_search",
        "impact_item_write",
        "change_log_write",
    ],
}

# 检索侧重提示：只作为展示 / 前端说明，绝不传给模型让它自行决策
MODE_EMPHASIS: dict[str, str] = {
    MODE_ROUTINE: "A2 按零件号查双向 BOM 邻域，A3 多意图检索补齐依据（file+page），A4 校验 BOM_NODE + WORK_INSTRUCTION 各至少一条",
    MODE_MISS_SCAN: "A3 侧重多意图 doc_search 与边界候选槽，优先补齐依据与 WORK_INSTRUCTION，避免漏列（漏列不可接受）",
    MODE_VERSION_CHANGE: "A2 侧重换版邻域（旧版→新版）召回，A3 侧重检索换版后作业指导书与替代件文档，A4 复核新旧版本对象",
}

# 关键词表：命中即记录到 signals；中文按子串、英文按小写子串匹配（纯规则，无模型）
KEYWORDS: dict[str, tuple[str, ...]] = {
    MODE_MISS_SCAN: (
        "漏列",
        "漏项",
        "漏检",
        "漏掉",
        "遗漏",
        "有没有列全",
        "是否列全",
        "列全",
        "列齐",
        "查漏",
        "排查",
        "补充",
        "补列",
        "补全",
        "补录",
        "缺项",
        "缺失",
        "不全",
        "完整性",
        "范围",
        "覆盖",
        "找全",
        "查全",
        "还有没有",
        "再查一遍",
    ),
    MODE_VERSION_CHANGE: (
        "换版",
        "升版",
        "改版",
        "版本变更",
        "版本升级",
        "版本",
        "版次",
        "升级",
        "替代",
        "替换",
        "旧版",
        "新版",
        "换图",
        "version",
        "rev",
    ),
}

# 命中优先级：漏列是项目最高红线，故 MISS_SCAN 优先于 VERSION_CHANGE；都未命中走 ROUTINE
PRIORITY: tuple[str, ...] = (MODE_MISS_SCAN, MODE_VERSION_CHANGE)

# 前端 mode 参数别名（大小写与中划线/下划线兼容）；非法输入一律降级 auto
MODE_ALIASES: dict[str, str] = {
    "auto": "auto",
    "": "auto",
    "routine": MODE_ROUTINE,
    "miss_scan": MODE_MISS_SCAN,
    "miss-scan": MODE_MISS_SCAN,
    "miss": MODE_MISS_SCAN,
    "version_change": MODE_VERSION_CHANGE,
    "version-change": MODE_VERSION_CHANGE,
    "version": MODE_VERSION_CHANGE,
}


def normalize_mode(mode: str) -> str | None:
    """把前端传入的 mode 归一化为 ``ALL_MODES`` 之一或 ``"auto"``。

    无法识别时返回 None（由调用方降级为自动路由），保证非法入参不 500。
    """
    key = str(mode or "").strip().lower()
    target = MODE_ALIASES.get(key)
    return target if target in ("auto", *ALL_MODES) else None


def retrieval_emphasis(mode: str) -> str:
    """返回该模式的检索侧重提示（纯展示用，不参与工具选择）。"""
    return MODE_EMPHASIS.get(mode, MODE_EMPHASIS[DEFAULT_MODE])


def route(text: str) -> dict[str, Any]:
    """用关键词规则把输入分到三种执行模式之一（纯 Python，不调用模型）。

    返回字段固定为 ``{mode, label, reason, signals, tools}``：
    - ``signals`` 为命中的关键词（按优先级顺序、去重）；
    - ``tools`` 为建议工具，只取 ``ALLOWED_TOOLS`` 中的名字。
    """
    content = str(text or "").lower()
    signals: list[str] = []
    hit_mode: str | None = None
    hit_keywords: list[str] = []

    # 按优先级逐模式匹配：先命中者决定 mode，后面模式命中的词仍记入 signals 供解释
    for candidate in PRIORITY:
        matched: list[str] = []
        for keyword in KEYWORDS[candidate]:
            if keyword.lower() in content and keyword not in signals:
                matched.append(keyword)
                signals.append(keyword)
        if matched and hit_mode is None:
            hit_mode = candidate
            hit_keywords = matched

    mode = hit_mode or DEFAULT_MODE
    if hit_mode is None:
        reason = "未命中漏项排查/换版关键词，按默认常规 ECN 核对分流；由确定性规则直接判定，未调用模型选工具"
    else:
        # signals 保留全部命中词（含非胜出模式的词），便于解释优先级；reason 分开说明
        extra = [kw for kw in signals if kw not in hit_keywords]
        reason = (
            f"命中{MODE_LABELS[mode]}关键词：{'、'.join(hit_keywords)}"
            + (f"；同时命中其它模式关键词：{'、'.join(extra)}" if extra else "")
            + f"（优先级：{' > '.join((*PRIORITY, DEFAULT_MODE))}）；"
            "由确定性规则直接判定，未调用模型选工具"
        )
    return {
        "mode": mode,
        "label": MODE_LABELS[mode],
        "reason": reason,
        "signals": signals,
        "tools": list(MODE_TOOLS[mode]),
    }


def decide(text: str, mode: str = "auto") -> dict[str, Any]:
    """在 ``route`` 基础上支持前端强制模式；auto / 非法值都走自动路由。

    强制模式只改"展示与检索侧重提示"的分流标签，不触碰 A1–A5 业务链，
    也不让模型介入工具选择（红线）。
    """
    decision = route(text)
    target = normalize_mode(mode)
    if target is None or target == "auto" or target == decision["mode"]:
        return decision
    return {
        "mode": target,
        "label": MODE_LABELS[target],
        "reason": (
            f"前端强制指定模式 {target}（原文自动路由为 {decision['mode']}）；"
            "仍由确定性规则执行，未调用模型选工具"
        ),
        "signals": list(decision["signals"]),
        "tools": list(MODE_TOOLS[target]),
    }
