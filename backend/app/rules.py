# -*- coding: utf-8 -*-
"""可复用的业务规则（验收 F-05 的服务端强制点集中在此）。

路由层只负责编排，具体约束判定统一放这里，避免规则散落、便于校验。
"""
from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.constants import (
    ECN_TRANSITIONS,
    REQUIRED_OBJECT_TYPES,
    Code,
    Role,
    SignoffStatus,
)
from app.errors import BizError
from app.models import ChangeLog, Ecn, ImpactItem, Signoff, SysUser


def assert_transition(src: str, dst: str) -> None:
    """状态机：不在合法跃迁表内一律拒绝（非法跃迁 1005 / 409）。"""
    if dst not in ECN_TRANSITIONS.get(src, ()):
        raise BizError(Code.ILLEGAL_STATUS, f"非法状态跃迁：{src} → {dst}", 409)


def has_evidence(item: ImpactItem) -> bool:
    """依据出处判定（D1 第 1 / 6 问 A：文件名 + 页码即为有效依据）。

    按任务口径收紧为：evidence_file 与 evidence_page 均须非空；
    evidence_bom_row 仅作可选的行号补充定位，不单独构成依据。
    db_schema 第 5 节「文件 / 页码 / 行号相关字段至少一项非空」是更宽的最低要求，
    本实现采用更严的 D1 口径，差异见 backend/README.md。
    """
    file_ok = bool(item.evidence_file and str(item.evidence_file).strip())
    page_ok = bool(item.evidence_page and str(item.evidence_page).strip())
    return file_ok and page_ok


def assert_write_role(role: str) -> None:
    """写操作统一角色门禁：仅工艺员（ENGINEER）本人可执行写操作。

    管理员与其它角色一律拒绝。REST 写接口与智能体人工确认闸门共用此口径，
    避免两条入口对「谁能写」给出不同判定；只读与会签动作不经过此函数。
    """
    if str(role or "").upper() != Role.ENGINEER.value:
        raise BizError(Code.NO_PERMISSION, "仅工艺员可执行写操作，其余角色只读 / 会签", 403)


def assert_submit_rules(items: Sequence[ImpactItem]) -> None:
    """提交会签前置校验：逐条依据出处 + 必需影响对象类型。

    - 无依据出处的项不得进入待签清单（1007）；
    - 至少一条 BOM 节点 + 一条作业指导书，否则拒绝（1003，对应漏列指导书事故）。
    """
    if not items:
        raise BizError(Code.INVALID_PARAM, "影响清单为空，无法提交会签", 422)
    missing = [i.id for i in items if not has_evidence(i)]
    if missing:
        raise BizError(
            Code.MISSING_EVIDENCE,
            f"影响项缺少依据出处（文件 + 页码）：{missing}",
            422,
        )
    present = {i.object_type for i in items}
    lack = [t for t in REQUIRED_OBJECT_TYPES if t not in present]
    if lack:
        lack_cn = "、".join(
            {"BOM_NODE": "BOM 节点", "WORK_INSTRUCTION": "作业指导书"}.get(t, t) for t in lack
        )
        raise BizError(
            Code.INVALID_PARAM,
            f"整份影响清单缺少必列类型：{lack_cn}（清单需至少各含 1 条 BOM 节点 + 作业指导书；"
            f"工序卡、检具清单可选，多列不罚）。当前缺：{lack_cn}",
            422,
        )


def latest_effective_signoff(db: Session, ecn_id: int, role: str) -> Signoff | None:
    """取某 ECN 某角色「本轮提交之后最新一条有效会签留痕」。

    signoff 是 append-only 历史表：同一角色多轮会签会留下多行；判定当前签字状态
    一律以最新一条「非 pending」记录为准。seed 预置的 status=pending 占位行视为
    「尚未签」，不计入有效会签。

    本轮起点＝最后一次 change_log.action='提交会签' 的时间。工艺员撤回提交后，
    旧签字留在历史里但不再计入当前轮；重新提交会写一条新的「提交会签」，
    之后各方必须重新确认，避免旧签字被复用到改过的清单上。
    pending → signed 的齐签判定与安全件质量签判定共用此函数，保证口径一致。
    """
    round_start = (
        db.query(func.max(ChangeLog.created_at))
        .filter(ChangeLog.ecn_id == ecn_id, ChangeLog.action == "提交会签")
        .scalar()
    )
    query = (
        db.query(Signoff)
        .filter(
            Signoff.ecn_id == ecn_id,
            Signoff.role == role,
            Signoff.status != SignoffStatus.PENDING.value,
        )
    )
    if round_start is not None:
        query = query.filter(
            func.coalesce(Signoff.signed_at, Signoff.created_at) >= round_start
        )
    return (
        query
        .order_by(Signoff.id.desc())
        .first()
    )


def assert_quality_sign_for_logged(db: Session, ecn: Ecn) -> None:
    """安全件进入 logged 前，必须有质量部本人已批准的会签（1008）。

    这是「安全件必须质量部人工签、系统不得代签」在状态机上的硬落点。除要求
    role=QUALITY 且最新一条非 pending 会签为 approved 外，还校验 approver 非空、
    且该 approver 在 sys_user 中真实存在、角色为 QUALITY，防止绕过路由直接入库的
    假签记录。会签记录只能由对应角色本人经 POST /signoffs 提交，管理员被明确拒绝。
    """
    if ecn.safety_flag != 1:
        return
    latest = latest_effective_signoff(db, ecn.id, Role.QUALITY.value)
    if latest is None or latest.status != SignoffStatus.APPROVED.value or not latest.approver:
        raise BizError(
            Code.MISSING_QUALITY_SIGN,
            "安全件缺少质量部本人已批准的会签，禁止登记台账 / 进入 logged",
            409,
        )
    signer = (
        db.query(SysUser)
        .filter(SysUser.username == latest.approver, SysUser.role == Role.QUALITY.value)
        .first()
    )
    if signer is None:
        raise BizError(
            Code.MISSING_QUALITY_SIGN,
            "安全件质量会签签字人不是有效的质量部用户，禁止进入 logged",
            409,
        )
