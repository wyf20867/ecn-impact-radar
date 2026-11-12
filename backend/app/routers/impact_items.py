# -*- coding: utf-8 -*-
"""影响项 CRUD：增删改只在 ECN 草稿态开放（人工确认点在提交会签之前）。"""
from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy.exc import IntegrityError

from app.constants import Code, EcnStatus, ItemStatus
from app.deps import CurrentUser, DbSession, EngineerUser
from app.errors import BizError, ok
from app.models import Ecn, ImpactItem
from app.schemas import (
    ImpactItemCreate,
    ImpactItemOut,
    ImpactItemUpdate,
    page_payload,
)

router = APIRouter(prefix="/impact-items", tags=["影响项"])


def _get_ecn_or_404(db, ecn_id: int) -> Ecn:
    ecn = db.get(Ecn, ecn_id)
    if ecn is None:
        raise BizError(Code.NOT_FOUND, "ECN 不存在", 404)
    return ecn


def _assert_editable(ecn: Ecn) -> None:
    # 只有草稿态（含驳回回流后的草稿）允许增删改清单
    if ecn.status != EcnStatus.DRAFT.value:
        raise BizError(Code.ILLEGAL_STATUS, "仅草稿状态可编辑影响清单", 409)


@router.get("")
def list_items(
    db: DbSession,
    current_user: CurrentUser,
    ecn_id: int | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict:
    """列表：按 ecn_id 筛选 + 分页。"""
    q = db.query(ImpactItem)
    if ecn_id is not None:
        q = q.filter(ImpactItem.ecn_id == ecn_id)
    total = q.count()
    rows = (
        q.order_by(ImpactItem.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [ImpactItemOut.model_validate(r).model_dump(mode="json") for r in rows]
    return ok(page_payload(items, total, page, page_size))


@router.post("")
def create_item(body: ImpactItemCreate, db: DbSession, current_user: EngineerUser) -> dict:
    """新增影响项：草稿态可暂存无依据项（依据在 submit 时逐条强制校验）。"""
    ecn = _get_ecn_or_404(db, body.ecn_id)
    _assert_editable(ecn)
    obj_type = body.object_type.strip().upper()
    if not obj_type:
        raise BizError(Code.INVALID_PARAM, "object_type 不能为空", 422)
    # 同一 ECN 下 object_ref 唯一，避免重复列项（db_schema 第 5 节）
    dup = (
        db.query(ImpactItem)
        .filter(
            ImpactItem.ecn_id == body.ecn_id,
            ImpactItem.object_ref == body.object_ref,
        )
        .first()
    )
    if dup is not None:
        raise BizError(Code.UNIQUE_CONFLICT, "该影响对象已存在", 409)

    item = ImpactItem(
        ecn_id=body.ecn_id,
        object_type=obj_type,
        object_ref=body.object_ref,
        evidence_file=body.evidence_file,
        evidence_page=body.evidence_page,
        evidence_bom_row=body.evidence_bom_row,
        source=body.source,
        status=ItemStatus.DRAFT.value,
        updated_by=current_user.username,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise BizError(Code.UNIQUE_CONFLICT, "该影响对象已存在", 409) from None
    db.refresh(item)
    return ok(ImpactItemOut.model_validate(item).model_dump(mode="json"))


@router.put("/{item_id}")
def update_item(
    item_id: int, body: ImpactItemUpdate, db: DbSession, current_user: EngineerUser
) -> dict:
    """修改影响项：仅草稿态；status 不可经此接口改动（仅工艺员）。

    显式 null 字段按「未提交」处理，避免把 NOT NULL 列写空导致 500。
    """
    item = db.get(ImpactItem, item_id)
    if item is None:
        raise BizError(Code.NOT_FOUND, "影响项不存在", 404)
    ecn = _get_ecn_or_404(db, item.ecn_id)
    _assert_editable(ecn)

    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if "object_type" in data and data["object_type"] is not None:
        data["object_type"] = str(data["object_type"]).strip().upper()
    # 若改了 object_ref，校验唯一性
    new_ref = data.get("object_ref")
    if new_ref is not None and new_ref != item.object_ref:
        dup = (
            db.query(ImpactItem)
            .filter(
                ImpactItem.ecn_id == item.ecn_id,
                ImpactItem.object_ref == new_ref,
                ImpactItem.id != item_id,
            )
            .first()
        )
        if dup is not None:
            raise BizError(Code.UNIQUE_CONFLICT, "该影响对象已存在", 409)
    for key, value in data.items():
        setattr(item, key, value)
    item.updated_by = current_user.username
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise BizError(Code.INVALID_PARAM, "更新触发数据约束冲突", 422) from None
    db.refresh(item)
    return ok(ImpactItemOut.model_validate(item).model_dump(mode="json"))


@router.delete("/{item_id}")
def delete_item(item_id: int, db: DbSession, current_user: EngineerUser) -> dict:
    """删除影响项：仅草稿态。"""
    item = db.get(ImpactItem, item_id)
    if item is None:
        raise BizError(Code.NOT_FOUND, "影响项不存在", 404)
    ecn = _get_ecn_or_404(db, item.ecn_id)
    _assert_editable(ecn)
    db.delete(item)
    db.commit()
    return ok({"id": item_id})
