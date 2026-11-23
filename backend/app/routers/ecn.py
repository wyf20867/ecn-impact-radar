# -*- coding: utf-8 -*-
"""ECN 主表 CRUD、提交会签与人工发布。

写操作（增删改 / submit / publish）经 require_engineer 门禁，仅工艺员可写；
其余角色只读，管理员也不获得写权。
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.constants import Code, EcnStatus, ItemStatus, SignoffStatus
from app.deps import CurrentUser, DbSession, EngineerUser
from app.errors import BizError, ok
from app.models import ChangeLog, Ecn, ImpactItem, Signoff
from app.rules import assert_submit_rules, assert_transition
from app.schemas import EcnCreate, EcnOut, EcnUpdate, page_payload

router = APIRouter(prefix="/ecn", tags=["ECN"])


def _get_ecn_or_404(db, ecn_id: int) -> Ecn:
    ecn = db.get(Ecn, ecn_id)
    if ecn is None:
        raise BizError(Code.NOT_FOUND, "ECN 不存在", 404)
    return ecn


@router.get("/summary")
def ecn_summary(db: DbSession, current_user: CurrentUser) -> dict:
    """ECN 状态概览（只读）：一次 GROUP BY 统计各状态数量，供侧栏待办卡展示。

    不新增表、不写库；所有登录用户可读（业务数据跨角色共享，差异在权责）。
    状态取值与 EcnStatus 枚举一致，缺状态补 0，前端据此显示真实待办数。
    """
    rows = db.query(Ecn.status, func.count(Ecn.id)).group_by(Ecn.status).all()
    counts = {str(status): int(total) for status, total in rows if status}
    data = {status.value: counts.get(status.value, 0) for status in EcnStatus}
    return ok({"counts": data, "total": sum(data.values())})


@router.get("")
def list_ecn(
    db: DbSession,
    current_user: CurrentUser,
    part_no: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict:
    """列表：分页 + 按 part_no / status 筛选（只读，所有登录用户可看）。"""
    q = db.query(Ecn)
    if part_no:
        q = q.filter(Ecn.part_no == part_no)
    if status:
        q = q.filter(Ecn.status == status)
    total = q.count()
    # 按 ECN 编号降序：编号是 ECN-<年>-<4位序号>，新增单取最大序号+1，
    # 故降序即「新增的在最前面」（如 ECN-2026-0120 排在 0119 之前）。
    rows = (
        q.order_by(Ecn.ecn_no.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [EcnOut.model_validate(r).model_dump(mode="json") for r in rows]
    return ok(page_payload(items, total, page, page_size))


@router.post("")
def create_ecn(body: EcnCreate, db: DbSession, current_user: EngineerUser) -> dict:
    """新增 ECN：ecn_no 唯一，初始状态 draft（仅工艺员）。"""
    # 唯一性：先查后插，并兜底捕获并发下的唯一键冲突
    if db.query(Ecn).filter(Ecn.ecn_no == body.ecn_no).first() is not None:
        raise BizError(Code.UNIQUE_CONFLICT, "ecn_no 已存在", 409)
    ecn = Ecn(
        ecn_no=body.ecn_no,
        title=body.title,
        part_no=body.part_no,
        part_version=body.part_version,
        summary=body.summary,
        safety_flag=body.safety_flag,
        status=EcnStatus.DRAFT.value,
        created_by=current_user.username,
    )
    db.add(ecn)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise BizError(Code.UNIQUE_CONFLICT, "ecn_no 已存在", 409) from None
    db.refresh(ecn)
    return ok(EcnOut.model_validate(ecn).model_dump(mode="json"))


@router.get("/next-no")
def next_ecn_no(db: DbSession, current_user: CurrentUser) -> dict:
    """建议下一个 ECN 编号：ECN-<当前年>-<4 位序号>，取库内同年前缀最大序号 +1。"""
    year = datetime.now().year
    prefix = f"ECN-{year}-"
    rows = db.query(Ecn.ecn_no).filter(Ecn.ecn_no.like(f"{prefix}%")).all()
    max_seq = 0
    for (no,) in rows:
        tail = no[len(prefix):]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return ok({"ecn_no": f"{prefix}{max_seq + 1:04d}"})


@router.get("/part-candidates")
def part_candidates(db: DbSession, current_user: CurrentUser) -> dict:
    """零件号 / 版本候选（去重排序），供新增表单模糊补全；只读，不暴露 BOM 写路径。"""
    parts = [r[0] for r in db.query(Ecn.part_no).distinct().all() if r[0]]
    versions = [r[0] for r in db.query(Ecn.part_version).distinct().all() if r[0]]
    return ok({"part_no": sorted(parts), "part_version": sorted(versions)})


@router.get("/{ecn_id}")
def get_ecn(ecn_id: int, db: DbSession, current_user: CurrentUser) -> dict:
    """详情（只读）。"""
    ecn = _get_ecn_or_404(db, ecn_id)
    return ok(EcnOut.model_validate(ecn).model_dump(mode="json"))


@router.put("/{ecn_id}")
def update_ecn(
    ecn_id: int, body: EcnUpdate, db: DbSession, current_user: EngineerUser
) -> dict:
    """修改要点：仅草稿态可改，且不可经此接口改 status / ecn_no（仅工艺员）。

    显式传入 null 的字段按「未提交该字段」处理（exclude_none），避免把 NOT NULL
    列写空导致 500；提交阶段若仍触发数据库约束，转 1003 / 422。
    """
    ecn = _get_ecn_or_404(db, ecn_id)
    # 已提交及之后的状态不允许改要点，保证会签对象不被篡改
    if ecn.status != EcnStatus.DRAFT.value:
        raise BizError(Code.ILLEGAL_STATUS, "仅草稿状态可修改 ECN 要点", 409)
    for key, value in body.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(ecn, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise BizError(Code.INVALID_PARAM, "更新触发数据约束冲突", 422) from None
    db.refresh(ecn)
    return ok(EcnOut.model_validate(ecn).model_dump(mode="json"))


@router.delete("/{ecn_id}")
def delete_ecn(ecn_id: int, db: DbSession, current_user: EngineerUser) -> dict:
    """删除：仅「从未提交过、无任何留痕」的纯草稿可删（仅工艺员）。

    S3：驳回回流后的 draft 带着会签意见 / 驳回理由与台账事件，留痕不可丢；
    只要该 ECN 存在任何 Signoff 或 ChangeLog，一律拒绝删除（409 + 1005）。
    """
    ecn = _get_ecn_or_404(db, ecn_id)
    if ecn.status != EcnStatus.DRAFT.value:
        raise BizError(Code.ILLEGAL_STATUS, "仅草稿状态可删除 ECN", 409)
    has_signoff = (
        db.query(Signoff).filter(Signoff.ecn_id == ecn_id).first() is not None
    )
    has_log = (
        db.query(ChangeLog).filter(ChangeLog.ecn_id == ecn_id).first() is not None
    )
    if has_signoff or has_log:
        raise BizError(
            Code.ILLEGAL_STATUS,
            "存在会签 / 台账留痕，禁止删除",
            409,
        )
    # 纯草稿：仅清理尚未提交过、无留痕的关联影响项
    db.query(ImpactItem).filter(ImpactItem.ecn_id == ecn_id).delete()
    db.delete(ecn)
    db.commit()
    return ok({"id": ecn_id})


@router.post("/{ecn_id}/submit")
def submit_ecn(ecn_id: int, db: DbSession, current_user: EngineerUser) -> dict:
    """提交会签：draft -> pending（仅工艺员）。

    人工确认点放在提交之前：此动作逐条校验依据出处与必需影响对象类型，
    校验通过后把清单由 draft 统一确认为 confirmed，主单进入待签。
    """
    ecn = _get_ecn_or_404(db, ecn_id)
    assert_transition(ecn.status, EcnStatus.PENDING.value)
    items = db.query(ImpactItem).filter(ImpactItem.ecn_id == ecn_id).all()
    # 依据出处 + BOM 节点 / 作业指导书 的强制校验（验收 F-05）
    assert_submit_rules(items)

    for item in items:
        if item.status == ItemStatus.DRAFT.value:
            item.status = ItemStatus.CONFIRMED.value
            item.updated_by = current_user.username
    ecn.status = EcnStatus.PENDING.value

    # D1 第 11 问 A：3.5h = 纯编制时长、不含会签等待，需要取
    # ecn.created_at → 首次 pending 的时间差。6 张表禁止改结构、ecn.updated_at
    # 会被后续动作覆盖，无法留存「首次进入 pending」的时间点；因此用 change_log
    # 台账事件在提交时记一条「提交会签」，以该行 created_at 作为首次 pending
    # 时间戳（多轮驳回会留下多行，取最早一条）。会签等待之后的时长据此拆开，
    # 不重复计入编制工时。
    db.add(
        ChangeLog(
            ecn_id=ecn_id,
            action="提交会签",
            from_version=ecn.part_version,
            to_version=ecn.part_version,
            operator=current_user.username,
        )
    )
    db.commit()
    db.refresh(ecn)
    return ok(EcnOut.model_validate(ecn).model_dump(mode="json"))


@router.post("/{ecn_id}/withdraw")
def withdraw_ecn(ecn_id: int, db: DbSession, current_user: EngineerUser) -> dict:
    """撤回提交：pending -> draft（仅工艺员），直接退回影响项核对页改清单。

    与「撤回确认 / 退回重算」是两件事，不能混：
    - 撤回确认 / 退回：某个已确认的角色改变态度，必须写一条 signoff（append-only 会签证据）；
    - 撤回提交：制单人把整单收回草稿改清单，**不写 signoff**，只记一条台账事件。
      不管此前有没有人签过，都可以撤回；旧签字留痕不动，但不再计入新一轮。

    旧签字不会被删改：latest_effective_signoff 只认「本轮提交之后」的签字，
    撤回后重新提交会开新一轮，旧签字自然失效，各方须重新确认。
    """
    ecn = _get_ecn_or_404(db, ecn_id)
    if ecn.status != EcnStatus.PENDING.value:
        raise BizError(Code.ILLEGAL_STATUS, "仅「会签中」（pending）状态可撤回提交", 409)

    # 状态机：pending -> draft（清单回到可编辑）
    assert_transition(ecn.status, EcnStatus.DRAFT.value)
    ecn.status = EcnStatus.DRAFT.value
    # 提交时 draft -> confirmed 的项一并退回草稿态，与驳回回流保持一致
    db.query(ImpactItem).filter(
        ImpactItem.ecn_id == ecn_id,
        ImpactItem.status == ItemStatus.CONFIRMED.value,
    ).update({ImpactItem.status: ItemStatus.DRAFT.value})

    db.add(
        ChangeLog(
            ecn_id=ecn_id,
            action="撤回提交",
            from_version=ecn.part_version,
            to_version=ecn.part_version,
            operator=current_user.username,
        )
    )
    db.commit()
    db.refresh(ecn)
    data = EcnOut.model_validate(ecn).model_dump(mode="json")
    data["hint"] = "已撤回提交，清单回到可编辑；修改后请重新提交会签"
    return ok(data)


@router.post("/{ecn_id}/publish")
def publish_ecn(ecn_id: int, db: DbSession, current_user: EngineerUser) -> dict:
    """人工发布：logged -> published（仅工艺员）。

    红线：发布只能由登录用户显式调用本接口触发，系统内没有任何定时 / 后台触发点。
    PLM 只读引用，发布动作同样不写入任何外部系统。
    """
    ecn = _get_ecn_or_404(db, ecn_id)
    # 状态机：仅 logged 可发布，其余跃迁一律拒绝
    assert_transition(ecn.status, EcnStatus.PUBLISHED.value)
    ecn.status = EcnStatus.PUBLISHED.value

    # 台账留痕：记录发布时刻与操作人
    log = (
        db.query(ChangeLog)
        .filter(ChangeLog.ecn_id == ecn_id)
        .order_by(ChangeLog.id.desc())
        .first()
    )
    if log is not None:
        log.published_at = datetime.now()
        if not log.operator:
            log.operator = current_user.username
    db.commit()
    db.refresh(ecn)
    return ok(EcnOut.model_validate(ecn).model_dump(mode="json"))
