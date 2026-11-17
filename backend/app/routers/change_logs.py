# -*- coding: utf-8 -*-
"""变更台账：列表与登记（signed -> logged）。"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.constants import Code, EcnStatus, Role
from app.deps import CurrentUser, DbSession, EngineerUser
from app.errors import BizError, ok
from app.models import ChangeLog, Ecn
from app.rules import assert_quality_sign_for_logged, assert_transition
from app.schemas import ChangeLogCreate, ChangeLogOut, FollowUpCreate, page_payload

router = APIRouter(prefix="/change-logs", tags=["变更台账"])

# 发布后三个配合角色的跟进动作：动作名由服务端按角色固定，前端不能自报。
FOLLOW_UP_ACTIONS = {
    Role.QUALITY.value: "质量换版确认",
    Role.PURCHASE.value: "采购供应商通知",
    Role.WORKSHOP.value: "车间换版完成",
}


@router.get("")
def list_logs(
    db: DbSession,
    current_user: CurrentUser,
    ecn_id: int | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict:
    """台账列表：按 ecn_id 筛选 + 分页。"""
    q = db.query(ChangeLog)
    if ecn_id is not None:
        q = q.filter(ChangeLog.ecn_id == ecn_id)
    total = q.count()
    rows = (
        q.order_by(ChangeLog.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [ChangeLogOut.model_validate(r).model_dump(mode="json") for r in rows]
    return ok(page_payload(items, total, page, page_size))


@router.post("")
def create_log(body: ChangeLogCreate, db: DbSession, current_user: EngineerUser) -> dict:
    """登记台账：新增一行并把主单推进到 logged。

    安全件红线在此硬校验：缺质量部本人已批准会签时禁止进入 logged（1008）。
    """
    ecn = db.get(Ecn, body.ecn_id)
    if ecn is None:
        raise BizError(Code.NOT_FOUND, "ECN 不存在", 404)
    # 状态机：仅 signed -> logged
    assert_transition(ecn.status, EcnStatus.LOGGED.value)
    # 安全件必须质量部人工签，系统不得代签
    assert_quality_sign_for_logged(db, ecn)

    log = ChangeLog(
        ecn_id=body.ecn_id,
        action=body.action,
        from_version=body.from_version,
        to_version=body.to_version,
        operator=current_user.username,
        workshop_notified=body.workshop_notified,
    )
    db.add(log)
    ecn.status = EcnStatus.LOGGED.value
    db.commit()
    db.refresh(log)
    return ok(ChangeLogOut.model_validate(log).model_dump(mode="json"))


@router.post("/follow-up")
def create_follow_up(body: FollowUpCreate, db: DbSession, current_user: CurrentUser) -> dict:
    """发布后跟进留痕：质量 / 采购 / 车间各登记自己那一步已完成。

    - 仅已发布（published）的 ECN 可登记；工艺员走原有的登记 / 发布路径。
    - 只写 append-only change_log，不改主单状态、不改 BOM、不给车间推送任何自动动作。
    - 动作名按当前登录角色由服务端固定，operator 必为本人，防冒签。
    """
    action = FOLLOW_UP_ACTIONS.get(current_user.role)
    if action is None:
        raise BizError(Code.NO_PERMISSION, "仅质量 / 采购 / 车间可登记发布后跟进", 403)

    ecn = db.get(Ecn, body.ecn_id)
    if ecn is None:
        raise BizError(Code.NOT_FOUND, "ECN 不存在", 404)
    if ecn.status != EcnStatus.PUBLISHED.value:
        raise BizError(
            Code.ILLEGAL_STATUS,
            "仅已发布的 ECN 可登记跟进；请先完成登记台账与人工发布",
            409,
        )

    note = (body.note or "").strip()
    log = ChangeLog(
        ecn_id=body.ecn_id,
        action=f"{action}：{note}" if note else action,
        from_version=None,
        to_version=None,
        operator=current_user.username,
        workshop_notified=0,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return ok(ChangeLogOut.model_validate(log).model_dump(mode="json"))
