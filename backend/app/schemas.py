# -*- coding: utf-8 -*-
"""Pydantic V2 入参 / 出参模型与统一返回外壳。

入参一律用 BaseModel 校验；出参条目用 Out 模型（from_attributes）序列化；
列表统一用 page_payload 构造分页外壳。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.constants import Code, Role


class Resp(BaseModel):
    """统一返回外壳：所有接口都返回此结构。"""

    code: int = Code.OK
    msg: str = "ok"
    data: Any = None


class _ORMOut(BaseModel):
    """出参基类：允许直接从 SQLAlchemy ORM 对象转换。"""

    model_config = ConfigDict(from_attributes=True)


class UserOut(_ORMOut):
    id: int
    username: str
    role: str
    created_at: datetime | None = None


class EcnOut(_ORMOut):
    id: int
    ecn_no: str = ""
    title: str | None = None
    part_no: str | None = None
    part_version: str | None = None
    summary: str | None = None
    safety_flag: int = 0
    status: str = ""
    created_by: str | None = None
    created_at: datetime | None = None


class ImpactItemOut(_ORMOut):
    id: int
    ecn_id: int
    object_type: str | None = None
    object_ref: str | None = None
    evidence_file: str | None = None
    evidence_page: str | None = None
    evidence_bom_row: str | None = None
    source: str | None = None
    status: str | None = None
    updated_by: str | None = None
    updated_at: datetime | None = None


class SignoffOut(_ORMOut):
    id: int
    ecn_id: int
    role: str | None = None
    approver: str | None = None
    opinion: str | None = None
    status: str | None = None
    signed_at: datetime | None = None


class ChangeLogOut(_ORMOut):
    id: int
    ecn_id: int
    action: str | None = None
    from_version: str | None = None
    to_version: str | None = None
    operator: str | None = None
    workshop_notified: int = 0
    published_at: datetime | None = None
    created_at: datetime | None = None


# ---------- 入参模型 ----------


class RegisterIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    # bcrypt 5.x 对 >72 字节口令直接抛 ValueError；max_length 只按字符数校验，
    # 中文等多字节字符会漏，故再按字节数校验，避免注册时冒泡成 500。
    password: str = Field(min_length=6, max_length=72)
    role: str = Field(default=Role.ENGINEER.value)

    @field_validator("password")
    @classmethod
    def _password_within_bcrypt_limit(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("口令超过 72 字节，请缩短后重试")
        return v


class LoginIn(BaseModel):
    username: str
    password: str


class EcnCreate(BaseModel):
    ecn_no: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    part_no: str = Field(min_length=1, max_length=64)
    part_version: str = Field(default="", max_length=32)
    summary: str | None = None
    safety_flag: int = Field(default=0, ge=0, le=1)


class EcnUpdate(BaseModel):
    # 注意：status / ecn_no 不允许通过通用修改接口改动。
    # 状态只能通过 submit / publish / 会签 / 台账动作按状态机流转。
    title: str | None = Field(default=None, max_length=255)
    part_no: str | None = Field(default=None, max_length=64)
    part_version: str | None = Field(default=None, max_length=32)
    summary: str | None = None
    safety_flag: int | None = Field(default=None, ge=0, le=1)


class ImpactItemCreate(BaseModel):
    ecn_id: int
    object_type: str
    object_ref: str = Field(min_length=1, max_length=128)
    evidence_file: str | None = None
    evidence_page: str | None = None
    evidence_bom_row: str | None = None
    source: str = Field(default="manual")


class ImpactItemUpdate(BaseModel):
    # status 不允许经通用修改接口改动：confirmed 只能由 submit 校验后置位。
    object_type: str | None = None
    object_ref: str | None = Field(default=None, max_length=128)
    evidence_file: str | None = None
    evidence_page: str | None = None
    evidence_bom_row: str | None = None
    source: str | None = None


class SignoffCreate(BaseModel):
    ecn_id: int
    # 要签的角色，必须等于当前登录用户角色（仅本人可签 / 可改）
    role: str
    # approve 确认 / reject 驳回
    action: str
    opinion: str | None = None


class ChangeLogCreate(BaseModel):
    ecn_id: int
    action: str | None = None
    from_version: str | None = None
    to_version: str | None = None
    workshop_notified: int = Field(default=0, ge=0, le=1)


class FollowUpCreate(BaseModel):
    """发布后跟进留痕：质量 / 采购 / 车间各登记自己那一步的完成情况。

    动作由服务端按角色映射，前端不能自报动作；note 追加在动作后，不新增表字段。
    """
    ecn_id: int
    note: str | None = Field(default=None, max_length=200)


# ---------- 管理员用户管理（仅 ADMIN 可调） ----------


class AdminUserCreate(BaseModel):
    """管理员新建账号：可指定任意角色（含 ADMIN）；口令仍需受 bcrypt 72 字节上限约束。"""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=6, max_length=72)
    role: str = Field(default=Role.ENGINEER.value)

    @field_validator("password")
    @classmethod
    def _pw_limit(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("口令超过 72 字节，请缩短后重试")
        return v


class AdminUserUpdate(BaseModel):
    """管理员改账号：改角色或重置口令（口令留空则不修改）。"""

    role: str | None = None
    password: str | None = Field(default=None, max_length=72)

    @field_validator("password")
    @classmethod
    def _pw_limit_opt(cls, v: str | None) -> str | None:
        if v is not None and len(v.encode("utf-8")) > 72:
            raise ValueError("口令超过 72 字节，请缩短后重试")
        return v


def page_payload(
    items: list[dict[str, Any]], total: int, page: int, page_size: int
) -> dict[str, Any]:
    """统一分页外壳：{"items": [...], "total": n, "page": p, "page_size": s}。"""
    return {"items": items, "total": total, "page": page, "page_size": page_size}
