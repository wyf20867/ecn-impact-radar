# -*- coding: utf-8 -*-
"""会签：确认 / 驳回（append-only 留痕）。

D1 第 4 问 A：每次会签动作都是一条不可变留痕，签字人必须是当前登录用户本人，
管理员与跨角色一律拒绝；历史行绝不被改写。
D1 第 9 问 A：工艺 → 质量 → 采购 → 车间。D2 做软校验（返回顺序提示，不阻断），
顺序的强约束由 D4 智能体强化；安全件质量签则在 change_logs 登记时硬校验。
S1：pending → signed 必须对 SIGNOFF_ORDER 每个角色逐一校验「该角色最新一条
有效会签为 approved」，任一角色缺记录或非 approved 都保持 pending。
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query

from app.constants import (
    SIGNOFF_ORDER,
    Code,
    EcnStatus,
    ItemStatus,
    Role,
    SignoffStatus,
)
from app.deps import CurrentUser, DbSession
from app.errors import BizError, ok
from app.models import Ecn, ImpactItem, Signoff
from app.rules import assert_transition, latest_effective_signoff
from app.schemas import SignoffCreate, SignoffOut, page_payload

router = APIRouter(prefix="/signoffs", tags=["会签"])


@router.get("")
def list_signoffs(
    db: DbSession,
    current_user: CurrentUser,
    ecn_id: int | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict:
    """会签记录列表：按 ecn_id 筛选 + 分页（append-only，可查到多轮历史）。"""
    q = db.query(Signoff)
    if ecn_id is not None:
        q = q.filter(Signoff.ecn_id == ecn_id)
    total = q.count()
    rows = (
        q.order_by(Signoff.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [SignoffOut.model_validate(r).model_dump(mode="json") for r in rows]
    return ok(page_payload(items, total, page, page_size))


@router.post("")
def create_signoff(body: SignoffCreate, db: DbSession, current_user: CurrentUser) -> dict:
    """提交会签意见（确认或驳回）：每次动作新增一条 Signoff 留痕。"""
    # 红线 + D1 第 4 问 A：管理员不得代签，一律 403
    if current_user.role == Role.ADMIN.value:
        raise BizError(Code.NO_PERMISSION, "管理员不得代会签，仅会签人本人可签", 403)

    target_role = body.role.upper()
    allowed_roles = {r.value for r in Role}
    if target_role not in allowed_roles or target_role == Role.ADMIN.value:
        raise BizError(Code.INVALID_PARAM, "非法会签角色", 422)
    # 角色匹配：只能签自己角色那一栏，跨角色一律拒绝
    if current_user.role != target_role:
        raise BizError(Code.NO_PERMISSION, "角色不匹配，不能签署其他角色的会签", 403)
    action = body.action.lower()
    if action not in ("approve", "reject", "withdraw"):
        raise BizError(Code.INVALID_PARAM, "action 仅可为 approve / reject / withdraw", 422)

    ecn = db.get(Ecn, body.ecn_id)
    if ecn is None:
        raise BizError(Code.NOT_FOUND, "ECN 不存在", 404)
    # 确认只在会签中开放；已会签(signed)但未登台账时，允许签字人本人「退回」撤回自己的确认，
    # 用于签错纠正。登记台账(logged)及之后一律锁定，不可再改会签。
    signoff_open = ecn.status in (EcnStatus.PENDING.value, EcnStatus.SIGNED.value)
    if not signoff_open or (action == "approve" and ecn.status != EcnStatus.PENDING.value):
        raise BizError(
            Code.ILLEGAL_STATUS,
            "仅会签中(pending)可确认；已会签(signed)仅可本人退回纠错，登记台账后不再开放",
            409,
        )

    # 同一角色不可重复确认：最新一条有效会签已是 approved，再 approve 一律拒绝。
    # 若要改主意须先「退回」（走驳回回流），退回后重新提交会签才可再次确认。
    latest_mine = latest_effective_signoff(db, body.ecn_id, target_role)
    if (
        action == "approve"
        and latest_mine is not None
        and latest_mine.status == SignoffStatus.APPROVED.value
    ):
        raise BizError(
            Code.ILLEGAL_STATUS,
            f"{target_role} 已确认过，不能重复确认；如需修改请先退回重算",
            409,
        )
    # 未确认不可「撤回确认」：withdraw 是撤回本人已做出的确认，未确认时无从退起。
    # reject（真正驳回）不适用此限制——按 D1 第 9 问 A「驳回退回工艺员重算清单」，
    # 会签人发现依据不足即可直接驳回整单，无需先确认过；驳回后整单回 draft、清单可编辑
    # （见下方 REJECTED 分支）。两者语义严格区分，互不混用。
    if (
        action == "withdraw"
        and (latest_mine is None or latest_mine.status != SignoffStatus.APPROVED.value)
    ):
        raise BizError(
            Code.ILLEGAL_STATUS,
            f"{target_role} 尚未确认，不能撤回；请先「确认」本单，再决定是否撤回",
            409,
        )

    new_status = (
        SignoffStatus.APPROVED.value if action == "approve"
        else SignoffStatus.WITHDRAWN.value if action == "withdraw"
        else SignoffStatus.REJECTED.value
    )
    # S2 / D1 第 4 问 A：append-only。每次确认 / 驳回都 INSERT 一条不可变留痕，
    # 绝不 UPDATE 历史行；approver 落库为当前登录用户本人，signed_at 记本次动作时间。
    # 「仅会签人本人可改」在此重新表述为「每条留痕的签字人必须是当前登录用户本人」。
    rec = Signoff(
        ecn_id=body.ecn_id,
        role=target_role,
        approver=current_user.username,
        opinion=body.opinion,
        status=new_status,
        signed_at=datetime.now(),
    )
    db.add(rec)
    db.flush()

    # 顺序软校验：仅给出顺序提示，不阻断（强约束由 D4 智能体强化）
    hint: dict[str, object] = {
        "signoff_order": [r.value for r in SIGNOFF_ORDER],
        "note": "会签顺序为软校验，强约束由 D4 智能体强化；安全件质量签为硬约束",
    }

    if new_status == SignoffStatus.WITHDRAWN.value:
        # 本人撤回确认：只撤回自己这一栏，主单保持会签中；不动影响清单，
        # 不要求工艺员重交，本人或其他角色仍可继续确认。
        if ecn.status == EcnStatus.SIGNED.value:
            assert_transition(ecn.status, EcnStatus.PENDING.value)
            ecn.status = EcnStatus.PENDING.value
        hint["next"] = "已撤回你的确认，主单保持会签中；不影响其他人，你可以重新确认"
    elif new_status == SignoffStatus.REJECTED.value:
        # 真正的驳回：整单回到草稿（pending / signed 均可），影响清单恢复可编辑，
        # 由工艺员改完后重新提交会签——与「本人撤回确认」明确区分。
        assert_transition(ecn.status, EcnStatus.DRAFT.value)
        ecn.status = EcnStatus.DRAFT.value
        db.query(ImpactItem).filter(ImpactItem.ecn_id == body.ecn_id).update(
            {ImpactItem.status: ItemStatus.DRAFT.value}
        )
        hint["next"] = (
            "清单已退回草稿，可重算后再次提交"
            if target_role == Role.ENGINEER.value
            else "已驳回并退回草稿，工艺员需修改清单后重新提交会签"
        )
    else:
        # S1：pending -> signed 必须对 SIGNOFF_ORDER 每个角色逐一校验，
        # 以「该角色最新一条非 pending 会签」为准；seed 预置的 pending 占位行
        # 视为尚未签，不计入有效会签。任一角色缺记录或非 approved 都保持 pending。
        pending_roles: list[str] = []
        for role in SIGNOFF_ORDER:
            latest = latest_effective_signoff(db, body.ecn_id, role.value)
            if latest is None or latest.status != SignoffStatus.APPROVED.value:
                pending_roles.append(role.value)
        if not pending_roles:
            assert_transition(ecn.status, EcnStatus.SIGNED.value)
            ecn.status = EcnStatus.SIGNED.value
            db.query(ImpactItem).filter(
                ImpactItem.ecn_id == body.ecn_id,
                ImpactItem.status == ItemStatus.CONFIRMED.value,
            ).update({ImpactItem.status: ItemStatus.SIGNED.value})
            hint["next"] = "四方会签全部通过，主单进入 signed，可登记台账"
            hint["pending_roles"] = []
        else:
            hint["next"] = "仍有其他角色待会签，主单保持 pending"
            hint["pending_roles"] = pending_roles

    db.commit()
    db.refresh(rec)
    data = SignoffOut.model_validate(rec).model_dump(mode="json")
    data["hint"] = hint
    data["ecn_status"] = ecn.status
    return ok(data)
