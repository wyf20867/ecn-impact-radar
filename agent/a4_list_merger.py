# -*- coding: utf-8 -*-
"""A4｜影响清单合并（流程图节点 ①~⑧）。

① 接收带依据候选集 → ② 按 (ecn_id, object_ref) 去重合并 → ③ 必列类型校验 →
④ 调 ``impact_item_write``（MCP 写）产出 draft → ⑤ 人工确认闸门（增删改 +
勾选确认，默认拒绝）→ ⑥ 未确认则停 draft 并输出待确认清单 →
⑦ 确认后 ``assert_submit_rules`` 校验、``assert_transition(draft, pending)`` 推进 →
⑧ 写基线事件（change_log 中 action=提交会签，供 D6 取编制时长）。
兜底：整批拒绝、漏列拦截、无依据拦截。

题面红线：人工确认点必须在提交会签之前。未确认时绝不调用提交、绝不推进状态。
"""
from __future__ import annotations

from typing import Any

from base import (
    AgentResult,
    BizError,
    Ecn,
    EcnStatus,
    ImpactItem,
    ItemStatus,
    REQUIRED_OBJECT_TYPES,
    RunContext,
    SysUser,
    assert_submit_rules,
    assert_transition,
    assert_write_role,
    record,
)
from mcp_client import list_of, unwrap


def _has_ev(c: dict[str, Any]) -> bool:
    """依据出处唯一口径：文件 + 页码均非空。"""
    return bool(str(c.get("evidence_file") or "").strip()) and bool(
        str(c.get("evidence_page") or "").strip()
    )


def _is_confirmed(ctx: RunContext) -> bool:
    """人工确认闸门：仅显式传入真实、具写权限的工艺员本人时放行，默认拒绝。

    角色判定复用 rules.assert_write_role，与 REST 写接口 / 工具层同口径：
    管理员与非工艺员即使账号真实存在，也不得作为确认人放行清单提交。
    """
    name = (ctx.confirmed_by or "").strip()
    if not name:
        return False
    user = ctx.db.query(SysUser).filter(SysUser.username == name).first()
    if user is None:
        return False
    try:
        assert_write_role(str(user.role))
    except BizError:
        return False
    return True


async def run(ctx: RunContext, a3: AgentResult) -> AgentResult:
    """执行 A4：合并 → MCP 写 draft → 闸门（默认拒绝）→ 确认后推进 pending。"""
    src = a3.payload

    # ② 按 (ecn_id, object_ref) 去重合并；无依据项不进待签清单，转人工补录
    merged: dict[str, dict[str, Any]] = {}
    manual: list[dict[str, Any]] = [dict(m) for m in src.get("manual_supplement", [])]
    for c in src.get("candidates", []):
        ref = str(c.get("object_ref") or "").strip()
        if not ref:
            continue
        if c.get("evidence_missing") or not _has_ev(c):
            manual.append(
                {
                    "object_type": c.get("object_type"),
                    "object_ref": ref,
                    "reason": "依据缺失（文件+页码不全），不进待签清单，转人工补录",
                }
            )
            continue
        if ref in merged:
            merged[ref]["reason"] = (
                str(merged[ref].get("reason") or "") + "；" + str(c.get("reason") or "")
            ).strip("；")[:200]
            continue
        merged[ref] = {
            "object_type": str(c.get("object_type") or "").strip(),
            "object_ref": ref,
            "evidence_file": str(c.get("evidence_file") or "").strip(),
            "evidence_page": str(c.get("evidence_page") or "").strip(),
            "evidence_bom_row": str(c.get("evidence_bom_row") or "").strip(),
            "source": str(c.get("source") or "agent").strip() or "agent",
            "updated_by": ctx.confirmed_by or "local-repro",
            # reason 仅作解释，截断避免历史同类 ECN 来源不断累积撑大运行记录
            "reason": str(c.get("reason") or "")[:200],
        }
    items = list(merged.values())

    # ③ 必列类型预检（最终仍以 ⑦ 的 assert_submit_rules 强校验为准）
    present = {i["object_type"] for i in items}
    precheck_lack = [t for t in REQUIRED_OBJECT_TYPES if t not in present]

    # ④ 调 impact_item_write（MCP 写），产出 status=draft
    write_args: dict[str, Any] = {"ecn_id": ctx.ecn_id, "items": items}
    # 运行记录里只记入参摘要，避免把整批 items（含长说明）塞进 JSONL
    write_args_brief: dict[str, Any] = {
        "ecn_id": ctx.ecn_id,
        "item_count": len(items),
        "sample_refs": [i["object_ref"] for i in items[:3]],
    }
    write_res = unwrap(await ctx.tools["impact_item_write"].ainvoke(write_args))
    tool_calls: list[dict[str, Any]] = [
        {"tool": "impact_item_write", "args": {"ecn_id": ctx.ecn_id, "item_count": len(items)},
         "code": write_res.get("code")}
    ]

    # 兜底：整批拒绝（含无依据项混入、字段不全），不推进状态
    if write_res.get("code") != 0:
        data = write_res.get("data") if isinstance(write_res.get("data"), dict) else {}
        record(
            ctx,
            agent_id="A4",
            task_judgement="合并去重后写 impact_item，工具整批拒绝，停在 draft",
            tool_choice="impact_item_write（MCP 写，整批拒绝）",
            call_args=write_args_brief,
            call_result={"code": write_res.get("code"), "rejected": data.get("rejected", [])},
            writes=[],
            failure_handling="整批拒绝、漏列拦截、无依据拦截：不推进状态，转人工",
            llm_mode="not_used",
            tool_names=["impact_item_write"],
            tool_outcomes=[{"tool": "impact_item_write", "code": write_res.get("code")}],
        )
        return AgentResult(
            agent_id="A4",
            ok=False,
            payload={
                "gated": False,
                "blocked": True,
                "status": EcnStatus.DRAFT.value,
                "batch_rejected": bool(data.get("batch_rejected")),
                "rejected": data.get("rejected", []),
                "precheck_lack": precheck_lack,
            },
            errors=[f"impact_item_write 整批拒绝：{write_res.get('msg')}"],
            tool_calls=tool_calls,
            llm_mode="not_used",
        )

    inserted = list_of(write_res, "inserted")
    skipped = list_of(write_res, "skipped")

    # ⑤⑥ 人工确认闸门（默认拒绝）：未确认停 draft，输出待确认清单，绝不提交/推进
    if not _is_confirmed(ctx):
        pending_confirm = [
            {
                "object": i["object_ref"],
                "object_type": i["object_type"],
                "evidence_file": i["evidence_file"],
                "evidence_page": i["evidence_page"],
                "source": i["source"],
            }
            for i in items
        ]
        record(
            ctx,
            agent_id="A4",
            task_judgement="清单已写 draft；人工确认闸门默认拒绝，停在 draft 出待确认清单",
            tool_choice="impact_item_write（MCP 写 draft）；未确认不调用提交/状态推进",
            call_args=write_args_brief,
            call_result={"inserted": len(inserted), "skipped": len(skipped), "gated": True},
            writes=["impact_item.*（MCP，status=draft）"],
            failure_handling="未显式确认人则拒绝放行，输出待确认清单，不写基线事件、不推进状态",
            llm_mode="not_used",
            tool_names=["impact_item_write"],
            tool_outcomes=[{"tool": "impact_item_write", "code": write_res.get("code")}],
        )
        return AgentResult(
            agent_id="A4",
            ok=True,
            payload={
                "gated": True,
                "status": EcnStatus.DRAFT.value,
                "pending_confirm": pending_confirm,
                "manual_supplement": manual,
                "inserted": len(inserted),
                "skipped": len(skipped),
                "precheck_lack": precheck_lack,
            },
            writes=["impact_item.*"],
            tool_calls=tool_calls,
            llm_mode="not_used",
        )

    # ⑦ 确认后：规则强校验（逐条依据 + 必列类型）+ 合法跃迁校验，再推进 draft→pending
    ctx.db.commit()  # 结束当前事务快照，确保读到 MCP 独立连接刚写入的影响项
    db_items = ctx.db.query(ImpactItem).filter(ImpactItem.ecn_id == ctx.ecn_id).all()
    try:
        assert_submit_rules(db_items)
        assert_transition(EcnStatus.DRAFT.value, EcnStatus.PENDING.value)
    except BizError as exc:
        record(
            ctx,
            agent_id="A4",
            task_judgement="人工已确认，提交前置规则强校验拦截（漏列/无依据/非法跃迁）",
            tool_choice="backend/app/rules.py: assert_submit_rules + assert_transition",
            call_args={"ecn_id": ctx.ecn_id, "item_count": len(db_items)},
            call_result={"code": exc.code, "msg": exc.msg},
            writes=[],
            failure_handling="漏列拦截 / 无依据拦截：停在 draft，不推进状态",
            llm_mode="not_used",
            tool_names=["impact_item_write"],
        )
        return AgentResult(
            agent_id="A4",
            ok=False,
            payload={
                "gated": False,
                "blocked": True,
                "status": EcnStatus.DRAFT.value,
                "code": exc.code,
                "precheck_lack": precheck_lack,
                "manual_supplement": manual,
            },
            errors=[f"提交前置校验拦截（{exc.code}）：{exc.msg}"],
            tool_calls=tool_calls,
            llm_mode="not_used",
        )

    ecn = ctx.db.query(Ecn).filter(Ecn.id == ctx.ecn_id).first()
    ecn.status = EcnStatus.PENDING.value  # ECN 状态字段：SQLAlchemy 直连读写
    # 影响项状态字段 draft→confirmed：MCP 无改状态工具，按「状态字段直连」口径用 ORM 赋值
    for item in db_items:
        item.status = ItemStatus.CONFIRMED.value
        item.updated_by = ctx.confirmed_by
    ctx.db.commit()

    # ⑧ 写基线事件：change_log action=提交会签（供 D6 取编制时长）
    log_args: dict[str, Any] = {
        "ecn_id": ctx.ecn_id,
        "action": "提交会签",
        "from_version": ctx.part_version,
        "to_version": ctx.part_version,
        "operator": ctx.confirmed_by,
    }
    log_res = unwrap(await ctx.tools["change_log_write"].ainvoke(log_args))
    tool_calls.append(
        {"tool": "change_log_write", "args": log_args, "code": log_res.get("code")}
    )

    record(
        ctx,
        agent_id="A4",
        task_judgement="人工确认放行→规则强校验→draft→pending→写提交会签基线事件",
        tool_choice="impact_item_write（MCP 写） + rules.py 校验 + change_log_write（基线事件）",
        call_args=write_args_brief,
        call_result={
            "inserted": len(inserted),
            "confirmed_items": len(db_items),
            "transition": "draft→pending",
            "baseline_code": log_res.get("code"),
        },
        writes=[
            "impact_item.*（MCP 写入 draft）",
            "ecn.status: draft→pending（SQLAlchemy 直连）",
            "impact_item.status: draft→confirmed（状态字段直连）",
            "change_log.*（MCP，action=提交会签）",
        ],
        failure_handling="整批拒绝 / 漏列拦截 / 无依据拦截均由规则与工具共同保证，拦截即停 draft",
        llm_mode="not_used",
        tool_names=["impact_item_write", "change_log_write"],
        tool_outcomes=[{"tool": c["tool"], "code": c.get("code")} for c in tool_calls],
    )
    return AgentResult(
        agent_id="A4",
        ok=True,
        payload={
            "gated": False,
            "status": EcnStatus.PENDING.value,
            "submitted_items": len(items),
            "confirmed_items": len(db_items),
            "inserted": len(inserted),
            "skipped": len(skipped),
            "baseline_event": log_res.get("data") if isinstance(log_res.get("data"), dict) else {},
            "manual_supplement": manual,
            "precheck_lack": precheck_lack,
        },
        writes=["impact_item.*", "ecn.status", "impact_item.status", "change_log.*"],
        tool_calls=tool_calls,
        llm_mode="not_used",
    )
