# -*- coding: utf-8 -*-
"""本地 Qwen（Ollama）封装：模型只做「抽取与解释」，绝不参与业务决策。

设计红线：
- 模型仅用于 A1 抽取要点、A2 生成一句人话理由、A3 生成检索词/依据摘要；
  依据校验、必列类型校验、状态推进、安全件拦截、人工确认闸门、签字人校验
  一律由确定性规则与 ``backend/app/rules.py`` 决定，模型输出不得改写状态或签字。
- ``safe_json_invoke`` 用 ``asyncio.wait_for`` 做可取消的硬超时：解析失败、超时、
  服务不可用一律回退到规则策略并标注 ``llm_mode=rule_fallback``，绝不阻断业务链。
- 回退原因不再被静默吞掉：模块级 ``LAST_FALLBACK_REASON``（含 reason / elapsed_s）
  与 ``[llm] fallback reason=...`` 日志供 README 与排障引用；``LAST_RAW_OUTPUT``
  记录最近一次模型原始输出，供 llm_smoke 打印。原因不塞进返回的业务 payload。
- ``ECN_LLM_ENABLED=0`` 可强制全程走规则（便于 CI 无模型复跑）。
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama import ChatOllama

ECN_OLLAMA_MODEL: str = os.environ.get("ECN_OLLAMA_MODEL", "qwen3.5:2b")
ECN_OLLAMA_BASE_URL: str = os.environ.get(
    "ECN_OLLAMA_BASE_URL", "http://127.0.0.1:11434"
)
# 单次模型调用硬超时（秒）：短 prompt 下实测本机 2B 模型 8~60 秒方能返回，
# 复杂指令会陷入长生成（放到 150 秒仍超时），故默认放宽到 90；ECN_LLM_TIMEOUT 可覆盖。
# ChatOllama(timeout=...) 与 asyncio.wait_for(..., timeout=...) 共用同一个值，不再打架。
LLM_TIMEOUT: float = float(os.environ.get("ECN_LLM_TIMEOUT", "90"))

# 最近一次回退原因与模型原始输出：纯可观测变量，不随业务 payload 回到下游。
LAST_FALLBACK_REASON: dict[str, str] = {}
LAST_RAW_OUTPUT: str = ""


def get_llm() -> ChatOllama:
    """返回本地 Qwen 客户端。format=json 让模型只吐 JSON，便于稳定解析。

    本机 qwen3.5:2b 是 thinking 型：LangChain 默认让 qwen3 走 chat 思考模式，实测
    同一段短 prompt 一次抽取 90 秒仍未返回（并非冷启动，是长思考占满生成）；关掉
    reasoning（对应 Ollama 的 think=false）后约 2 秒即可返回。num_predict 再兜底
    限制生成长度，避免个别长生成把整次调用的超时预算吃满。
    """
    return ChatOllama(
        model=ECN_OLLAMA_MODEL,
        base_url=ECN_OLLAMA_BASE_URL,
        temperature=0,
        timeout=LLM_TIMEOUT,
        format="json",
        reasoning=False,
        num_predict=128,
    )


def _prompt(system: str, human: str) -> ChatPromptTemplate:
    """构造 LCEL 用的对话模板；字面 JSON 花括号写成双写 ``{{ }}`` 转义，
    真正的模板变量（如 ``{ecn_text}``）才用单花括号，避免被当成变量解析。"""
    return ChatPromptTemplate.from_messages(
        [("system", system), ("human", human)]
    )


def extract_chain() -> Any:
    """A1 用：短 prompt 只抽 part_no 与 keywords，降低小模型长生成风险。

    设计红线：模型只给抽取建议与解释，关键字段由 A1 的规则/正则裁定；这里少给
    字段、少给中文长指令，实测可显著缩短生成、避免 2B 模型陷入长思考。
    """
    return _prompt(
        "从 ECN 原文抽取零件号与检索关键词。直接输出一行 JSON，不要思考过程、不要解释。",
        '只输出两个字段：part_no、keywords（3 到 5 个检索词）。'
        '格式：{{"part_no":"零件号","keywords":["词1","词2"]}}\n'
        "ECN 原文：\n{ecn_text}",
    ) | get_llm()


def reason_chain() -> Any:
    """A2 用：给候选影响项生成一句人话理由（解释用途，不参与召回决策）。"""
    return _prompt(
        "给候选影响对象写一句影响理由。直接输出一行 JSON，不要思考过程、不要解释。",
        '只输出字段 reason：一句中文。格式：{{"reason":"一句话"}}\n'
        "零件号：{part_no}\n候选对象：{refs}",
    ) | get_llm()


def query_chain() -> Any:
    """A3 用：为缺依据候选生成一句检索词（解释用途，不参与命中判定）。"""
    return _prompt(
        "生成一句中文检索词。直接输出一行 JSON，不要思考过程、不要解释。",
        '只输出字段 query：一句中文检索词。格式：{{"query":"检索词"}}\n'
        "变更要点：{brief}\n缺依据对象：{refs}",
    ) | get_llm()


def _extract_json(text: str) -> dict[str, Any]:
    """从模型输出里稳健地取出最外层 JSON 对象，容忍代码块/前后缀/思考残留。"""
    cleaned = str(text).strip()
    if "```" in cleaned:
        for i, part in enumerate(cleaned.split("```")):
            if i % 2 == 1:
                cleaned = part.strip()
                if cleaned.lower().startswith("json"):
                    cleaned = cleaned[4:].strip()
                break
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("模型输出中没有 JSON 对象")
    obj = json.loads(cleaned[start : end + 1])
    if not isinstance(obj, dict):
        raise ValueError("模型输出不是 JSON 对象")
    return obj


async def safe_json_invoke(
    chain: Any,
    payload: dict[str, Any],
    fallback: dict[str, Any],
    *,
    enabled: bool = True,
    timeout: float | None = None,
) -> tuple[dict[str, Any], str]:
    """调用 LCEL chain 并解析 JSON；任何失败都回退规则策略并留下可观测原因。

    返回 ``(结果字典, llm_mode)``，llm_mode 为 ``llm`` 或 ``rule_fallback``。
    ``enabled=False``（编排器 use_llm=False）或环境变量 ECN_LLM_ENABLED=0 时
    不发起任何模型请求，直接返回 fallback。
    ``timeout`` 未传时用模块级 ``LLM_TIMEOUT``；selftest 的「服务不可用」用例
    可传短值，避免整条 selftest 等 90 秒 × 3。
    成功清空 LAST_FALLBACK_REASON 并打印 ``[llm] ok elapsed=<秒>``；失败把
    异常类型/耗时写入 LAST_FALLBACK_REASON 并打印 ``[llm] fallback reason=...``，
    原因只留在模块级变量与日志里，绝不污染返回的业务 payload。
    """
    global LAST_RAW_OUTPUT
    if not enabled or os.environ.get("ECN_LLM_ENABLED", "1") == "0":
        return dict(fallback), "rule_fallback"
    budget: float = LLM_TIMEOUT if timeout is None else timeout
    started = time.monotonic()
    try:
        raw = await asyncio.wait_for(chain.ainvoke(payload), timeout=budget)
        text = raw.content if hasattr(raw, "content") else str(raw)
        LAST_RAW_OUTPUT = str(text)[:1000]
        parsed = _extract_json(text)
        elapsed = time.monotonic() - started
        LAST_FALLBACK_REASON.clear()
        print(f"[llm] ok elapsed={elapsed:.1f}")
        return parsed, "llm"
    except Exception as exc:  # 连接失败 / 超时被取消 / 非 JSON / 字段异常，一律回退
        elapsed = time.monotonic() - started
        reason = f"{type(exc).__name__}: {str(exc)[:120]}"
        LAST_FALLBACK_REASON.clear()
        LAST_FALLBACK_REASON["reason"] = reason
        LAST_FALLBACK_REASON["elapsed_s"] = f"{elapsed:.1f}"
        print(f"[llm] fallback reason={reason}")
        return dict(fallback), "rule_fallback"
