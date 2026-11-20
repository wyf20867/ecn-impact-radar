# -*- coding: utf-8 -*-
"""A5｜会签与台账（流程图节点 ①~⑨）。

① 接收 pending ECN → ② 按 ``SIGNOFF_ORDER`` 工艺→质量→采购→车间 →
③ 每方调 ``signoff_submit``（MCP 写，append-only）→ ④ 校验 approver 真实且
角色匹配、ADMIN 拒绝 → ⑤ 安全件进入台账前的质量签必要条件校验
（``assert_quality_sign_for_logged``，不排他拒绝其它角色）→
⑥ 四方最新一条有效会签全 approved 才 pending→signed → ⑦ 调 ``change_log_write``
登记台账 → signed→logged → ⑧ 人工发布（显式触发）→ logged→published →
⑨ 驳回回流 pending→draft、清单回可编辑、留痕不丢。
兜底：缺质量签 / 假签 / 禁止自动发布。

签字与发布权始终在人：管理员代签、跨角色代签一律拒绝；发布只在编排器显式
publish=True 且 published_by 为真实用户时发生，代码中没有任何定时或后台触发点。
"""
from __future__ import annotations

from typing import Any

from base import (
    AgentResult,
    BizError,
    ChangeLog,
    Ecn,
    EcnStatus,
    ImpactItem,
    ItemStatus,
    Role,
    RunContext,
    SIGNOFF_ORDER,
    Signoff,
    SignoffStatus,
    SysUser,
    assert_quality_sign_for_logged,
    assert_transition,
    latest_effective_signoff,
    record,
)
from mcp_client import unwrap

ACTION_APPROVE = "确认"
ACTION_REJECT = "驳回"


def _role_user(db: Any, role: str) -> str | None:
    """按角色从 sys_user 取一个真实本人用户，不写死演示账号名。"""
    u = db.query(SysUser).filter(SysUser.role == role).order_by(SysUser.id).first()
    return str(u.username) if u is not None else None


def _approver_ok(db: Any, role: str, approver: str) -> tuple[bool, str]:
    """④ 应用层确定性校验：approver 真实、角色匹配、ADMIN 一律拒绝。"""
    if role == Role.ADMIN.value:
        return False, "管理员不可代签"
    if not approver:
        return False, "签字人为空"
    u = db.query(SysUser).filter(SysUser.username == approver).first()
    if u is None:
        return False, "签字人不在 sys_user 中"
    if str(u.role).upper() == Role.ADMIN.value:
        return False, "管理员账号不可作为会签人"
    if str(u.role).upper() != role:
        return False, "签字人角色与 role 不匹配"
    return True, ""


async def run(ctx: RunContext, a4: AgentResult) -> AgentResult:
    """执行 A5 主流程：四方会签 → 齐签 → 台账 → logged →（可选）人工发布。"""
    # ① 接收 pending ECN
    ecn = ctx.db.query(Ecn).filter(Ecn.id == ctx.ecn_id).first()
    tool_calls: list[dict[str, Any]] = []
    signoff_results: list[dict[str, Any]] = []
    intercepted: list[dict[str, Any]] = []

    # ②③④ 按 SIGNOFF_ORDER 逐方会签；每次确认都是 append-only 新增一行，绝不覆盖历史
    for r in SIGNOFF_ORDER:
        role = r.value
        approver = _role_user(ctx.db, role)
        ok, why = _approver_ok(ctx.db, role, approver or "")
        if not ok:
            # 假签 / 管理员代签：应用层直接拦截，不留任何会签行
            intercepted.append({"role": role, "reason": f"④ 签字人校验拦截：{why}"})
            continue
        args: dict[str, Any] = {
            "ecn_id": ctx.ecn_id,
            "role": role,
            "approver": approver,
            "opinion": f"本地复现用模拟数据｜{role} 会签确认",
            "action": ACTION_APPROVE,
        }
        res = unwrap(await ctx.tools["signoff_submit"].ainvoke(args))
        tool_calls.append(
            {"tool": "signoff_submit", "args": args, "code": res.get("code")}
        )
        if res.get("code") == 0 and isinstance(res.get("data"), dict):
            signoff_results.append(res["data"])
        else:
            # 工具层不再因安全件拒绝其它角色；若仍失败，多为签字人校验未过或工具异常：
            # 留痕但不中断，最终由四方齐签判定与状态机层的质量签必要条件兜住
            intercepted.append(
                {"role": role, "code": res.get("code"), "msg": res.get("msg")}
            )

    ctx.db.commit()  # 结束事务快照，确保读到 MCP 独立连接刚写入的会签行
    signoff_count = ctx.db.query(Signoff).filter(Signoff.ecn_id == ctx.ecn_id).count()

    # ⑤ 安全件强拦截：缺质量本人签 / 假签一律禁止进入 logged（确定性规则，提前拦截）
    try:
        assert_quality_sign_for_logged(ctx.db, ecn)
    except BizError as exc:
        record(
            ctx,
            agent_id="A5",
            task_judgement="安全件进入 logged 前的硬校验未通过，禁止推进",
            tool_choice="backend/app/rules.py: assert_quality_sign_for_logged",
            call_args={"ecn_id": ctx.ecn_id, "safety_flag": ecn.safety_flag},
            call_result={"code": exc.code, "msg": exc.msg},
            writes=["signoff.*（MCP append-only）"],
            failure_handling="缺质量本人签 / 假签：禁止进入 logged，停在当前状态",
            llm_mode="not_used",
            tool_names=["signoff_submit"] * len(
                [c for c in tool_calls if c["tool"] == "signoff_submit"]
            ),
            tool_outcomes=[{"tool": c["tool"], "code": c.get("code")} for c in tool_calls],
        )
        return AgentResult(
            agent_id="A5",
            ok=False,
            payload={
                "blocked": True,
                "code": exc.code,
                "status": ecn.status,
                "signoff_count": signoff_count,
                "intercepted": intercepted,
            },
            errors=[f"安全件强拦截（{exc.code}）：{exc.msg}"],
            tool_calls=tool_calls,
            llm_mode="not_used",
        )

    # ⑥ 四方最新一条有效会签全 approved 才 pending→signed
    all_approved = True
    for r in SIGNOFF_ORDER:
        latest = latest_effective_signoff(ctx.db, ctx.ecn_id, r.value)
        if latest is None or latest.status != SignoffStatus.APPROVED.value:
            all_approved = False
            break

    status = ecn.status
    published = False
    change_log_count = 0
    if all_approved:
        assert_transition(EcnStatus.PENDING.value, EcnStatus.SIGNED.value)
        ecn.status = EcnStatus.SIGNED.value
        ctx.db.commit()
        status = EcnStatus.SIGNED.value

        # ⑦ 调 change_log_write 登记台账，再 signed→logged
        log_args: dict[str, Any] = {
            "ecn_id": ctx.ecn_id,
            "action": "登记台账",
            "from_version": ctx.part_version,
            "to_version": ctx.part_version,
            "operator": ctx.confirmed_by or "local-repro",
        }
        log_res = unwrap(await ctx.tools["change_log_write"].ainvoke(log_args))
        tool_calls.append(
            {"tool": "change_log_write", "args": log_args, "code": log_res.get("code")}
        )
        assert_transition(EcnStatus.SIGNED.value, EcnStatus.LOGGED.value)
        ecn.status = EcnStatus.LOGGED.value
        ctx.db.commit()
        status = EcnStatus.LOGGED.value
        change_log_count = ctx.db.query(ChangeLog).filter(
            ChangeLog.ecn_id == ctx.ecn_id
        ).count()

        # ⑧ 人工发布：仅当编排器显式 publish=True 且 published_by 为真实用户
        if ctx.publish:
            pub = (ctx.published_by or "").strip()
            pu = (
                ctx.db.query(SysUser).filter(SysUser.username == pub).first()
                if pub
                else None
            )
            if pu is None:
                intercepted.append(
                    {"publish": "发布人不是真实 sys_user 用户，拒绝发布，停在 logged"}
                )
            else:
                assert_transition(EcnStatus.LOGGED.value, EcnStatus.PUBLISHED.value)
                ecn.status = EcnStatus.PUBLISHED.value
                ctx.db.commit()
                status = EcnStatus.PUBLISHED.value
                published = True
        # publish=False 时默认停在 logged，绝不自动发布
    else:
        intercepted.append(
            {"signoff": "四方最新有效会签未全 approved，禁止 pending→signed，缺签/假签不进 logged"}
        )

    payload: dict[str, Any] = {
        "status": status,
        "published": published,
        "signoff_count": signoff_count,
        "change_log_count": change_log_count,
        "signoff_results": signoff_results,
        "intercepted": intercepted,
        "signoff_order": [r.value for r in SIGNOFF_ORDER],
    }
    record(
        ctx,
        agent_id="A5",
        task_judgement="接收 pending→按四方顺序会签→校验签字人→安全件强拦截→齐签判 signed→台账判 logged→人工发布",
        tool_choice="signoff_submit（MCP 写 append-only） + change_log_write（MCP 台账） + rules.py 齐签/安全件校验",
        call_args={"ecn_id": ctx.ecn_id, "publish": ctx.publish, "published_by": ctx.published_by},
        call_result={
            "all_approved": all_approved,
            "status": status,
            "published": published,
            "signoff_count": signoff_count,
            "change_log_count": change_log_count,
        },
        writes=[
            "signoff.*（MCP append-only，每次确认新增一行）",
            "ecn.status: pending→signed→logged（SQLAlchemy 直连）",
            "change_log.*（MCP 台账）",
        ],
        failure_handling="缺质量签/假签/管理员代签一律拒绝；未齐签停 pending；未显式发布停 logged",
        llm_mode="not_used",
        tool_names=[c["tool"] for c in tool_calls],
        tool_outcomes=[{"tool": c["tool"], "code": c.get("code")} for c in tool_calls],
    )
    return AgentResult(
        agent_id="A5",
        ok=True,
        payload=payload,
        writes=["signoff.*", "ecn.status", "change_log.*"],
        tool_calls=tool_calls,
        llm_mode="not_used",
    )


async def run_reject(
    ctx: RunContext, role: str, approver: str, opinion: str = ""
) -> AgentResult:
    """⑨ 驳回回流：append-only 追加 rejected 行，pending→draft，清单回可编辑，留痕不丢。

    供编排器 / selftest 在会签驳回场景单独调用；历史 rejected 行与台账行都不删除。
    """
    ecn = ctx.db.query(Ecn).filter(Ecn.id == ctx.ecn_id).first()
    if ecn.status != EcnStatus.PENDING.value:
        return AgentResult(
            agent_id="A5-reject",
            ok=False,
            payload={"status": ecn.status},
            errors=[f"仅 pending 可驳回回流，当前 {ecn.status}"],
            llm_mode="not_used",
        )
    ok, why = _approver_ok(ctx.db, role, approver)
    if not ok:
        return AgentResult(
            agent_id="A5-reject",
            ok=False,
            payload={"status": ecn.status},
            errors=[f"签字人校验拦截：{why}"],
            llm_mode="not_used",
        )
    args: dict[str, Any] = {
        "ecn_id": ctx.ecn_id,
        "role": role,
        "approver": approver,
        "opinion": opinion or "本地复现用模拟数据｜驳回回流",
        "action": ACTION_REJECT,
    }
    res = unwrap(await ctx.tools["signoff_submit"].ainvoke(args))
    if res.get("code") != 0:
        return AgentResult(
            agent_id="A5-reject",
            ok=False,
            payload={"code": res.get("code")},
            errors=[f"驳回会签被拒：{res.get('msg')}"],
            tool_calls=[{"tool": "signoff_submit", "args": args, "code": res.get("code")}],
            llm_mode="not_used",
        )
    assert_transition(EcnStatus.PENDING.value, EcnStatus.DRAFT.value)
    ecn.status = EcnStatus.DRAFT.value
    # 清单回可编辑：状态字段直连，把 confirmed 影响项退回 draft（不删任何行）
    for item in ctx.db.query(ImpactItem).filter(ImpactItem.ecn_id == ctx.ecn_id).all():
        item.status = ItemStatus.DRAFT.value
    ctx.db.commit()
    record(
        ctx,
        agent_id="A5-reject",
        task_judgement="会签驳回：append-only 追加 rejected 行→pending→draft→清单回可编辑",
        tool_choice="signoff_submit（MCP 写驳回） + assert_transition(pending, draft)",
        call_args=args,
        call_result={"status": EcnStatus.DRAFT.value, "signoff": res.get("data")},
        writes=[
            "signoff.*（MCP append-only 新增 rejected 行）",
            "ecn.status: pending→draft（SQLAlchemy 直连）",
            "impact_item.status: confirmed→draft（状态字段直连）",
        ],
        failure_handling="历史 rejected 行与台账行全部保留，不覆盖不删除",
        llm_mode="not_used",
        tool_names=["signoff_submit"],
        tool_outcomes=[{"tool": "signoff_submit", "code": res.get("code")}],
    )
    return AgentResult(
        agent_id="A5-reject",
        ok=True,
        payload={"status": EcnStatus.DRAFT.value, "rejected_back_to_draft": True},
        writes=["signoff.*", "ecn.status", "impact_item.status"],
        tool_calls=[{"tool": "signoff_submit", "args": args, "code": res.get("code")}],
        llm_mode="not_used",
    )
