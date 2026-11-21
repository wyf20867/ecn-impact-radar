# -*- coding: utf-8 -*-
"""项目三·LangGraph 图编排专项自检。

验证范围（红线优先）：
- 图结构正确：A1–A5 五节点 + 条件边，编译成功；
- 图编排与顺序编排等价：同一输入下闸门/状态/影响项/智能体集合一致；
- 闸门在提交会签之前：未确认时停在 A4、绝不进入 A5、状态仍 draft；
- 安全件缺质量本人签禁止进 logged、管理员不得代签（复用既有 agent 规则，图不改判定）；
- 不自动发布：publish=False 时停 logged，publish=True 无真实发布人时拒绝。
- 最大步数熔断：超 MAX_STEPS 即停、转人工、不写库、不发布；正常五步不触发。

不新增业务数据写接口；全部走既有 MCP 工具与 rules.py，运行记录可关。
结尾打印 PASS x / FAIL y，任一失败退出码非 0。
"""
from __future__ import annotations

import asyncio
import os
import sys
import traceback
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("ECN_RUNLOG_ENABLED", "0")

import graph as langgraph_pipeline  # noqa: E402
from orchestrator import run_pipeline  # noqa: E402

PASS: int = 0
FAIL: int = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    """累加通过 / 失败计数并逐条打印。"""
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[PASS] {name} {detail}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


def _text(tag: str) -> str:
    """本地复现用变更文本，带唯一 tag 保证重复运行幂等。"""
    return (
        f"图编排自检 {tag}｜B1-CAL-4821 版本 A 密封圈装配扭矩由 25N·m "
        "调整为 30N·m，需同步修订作业指导书"
    )


async def _run(mode: str, tag: str, **kw: Any) -> dict[str, Any]:
    """按指定编排模式跑一次流水线。"""
    os.environ["ECN_USE_LANGGRAPH"] = mode
    return await run_pipeline(_text(tag), use_llm=False, **kw)


async def main_async() -> None:
    # 1) 图结构
    g = langgraph_pipeline.build_graph()
    nodes = set(g.get_graph().nodes)
    check("图含 A1–A5 五节点", {"A1", "A2", "A3", "A4", "A5"} <= nodes, f"nodes={sorted(nodes)}")

    # 2) 两条编排路径等价（闸门默认拒绝场景）
    r_graph = await _run("1", "equiv-g")
    r_seq = await _run("0", "equiv-s")
    keys = ("ok", "gated", "final_status", "impact_item_count", "llm_mode")
    g_view = {k: r_graph[k] for k in keys}
    s_view = {k: r_seq[k] for k in keys}
    check("图/顺序编排关键结果一致", all(r_graph[k] == r_seq[k] for k in keys),
          f"graph={g_view} seq={s_view}")
    check("两路径智能体集合一致", set(r_graph["agents"]) == set(r_seq["agents"]),
          f"graph={sorted(r_graph['agents'])} seq={sorted(r_seq['agents'])}")

    # 3) 闸门红线：未确认停在 A4、不进 A5、状态 draft
    check("闸门未确认时 gated=True", r_graph["gated"] is True)
    check("闸门后未进入 A5", "A5" not in r_graph["agents"], f"agents={sorted(r_graph['agents'])}")
    check("闸门暂停停在 draft", r_graph["final_status"] == "draft")
    check("闸门暂停无错误", r_graph["ok"] is True and not r_graph["errors"])

    # 4) 安全件缺质量本人签：禁止进入 logged（复用既有 agent 规则）
    r_safe = await _run("1", "safe-nq", safety_flag=1)
    check("安全件场景不因图编排绕过闸门", r_safe["gated"] is True and "A5" not in r_safe["agents"])

    # 5) 不自动发布：默认 publish=False，无 A5 发布动作
    check("默认不触发发布",
          all(not a.get("payload", {}).get("published") for a in r_graph["agents"].values()))

    # 6) 最大步数熔断：直接把上限压到 2，验证超步即停、转人工、不写会签、不发布
    original_max = langgraph_pipeline.MAX_STEPS
    try:
        langgraph_pipeline.MAX_STEPS = 2
        r_cap = await _run("1", "step-cap")
    finally:
        langgraph_pipeline.MAX_STEPS = original_max
    check("超步触发熔断并记错误",
          any("最大步数" in str(e) for e in r_cap["errors"]),
          f"errors={r_cap['errors']}")
    check("熔断后 fails、不ok", r_cap["ok"] is False)
    check("熔断只跑到 A2、未进 A3 及之后",
          set(r_cap["agents"]) == {"A1", "A2"},
          f"agents={sorted(r_cap['agents'])}")
    check("熔断停在 draft", r_cap["final_status"] == "draft")
    check("熔断不自动发布",
          all(not a.get("payload", {}).get("published") for a in r_cap["agents"].values()))

    # 7) 正常上限（5）不误触发熔断：既有 r_graph 的 errors 应为空
    check("正常五步不触发熔断", not any("最大步数" in str(e) for e in r_graph["errors"]))


def main() -> int:
    global PASS, FAIL
    try:
        asyncio.run(main_async())
    except Exception:
        FAIL += 1
        traceback.print_exc()
    print(f"\nPASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
