# -*- coding: utf-8 -*-
"""6 张业务表的 SQLAlchemy ORM 映射。

字段与类型严格对齐 harness 目录 .workbuddy/specs/db_schema.sql（业务库 ecn_radar）的物理定义。
运行期只做读写，绝不改动表结构；建表脚本 backend/init_db.py 已禁用 create_all，
避免模型与 DDL 不完全一致时误建出缺列 / 默认值不一致的表。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _now() -> datetime:
    """统一取本地时间，作为时间字段的 Python 侧默认值（不依赖数据库默认值）。"""
    return datetime.now()


class SysUser(Base):
    """1. sys_user：登录注册与角色。"""

    __tablename__ = "sys_user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now, nullable=False
    )


class Ecn(Base):
    """2. ecn：ECN 主表，一份工程变更通知一条。"""

    __tablename__ = "ecn"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ecn_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    part_no: Mapped[str] = mapped_column(String(64), nullable=False)
    part_version: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    safety_flag: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now, nullable=False
    )


class ImpactItem(Base):
    """3. impact_item：影响项 + 依据出处（文件 / 页码 / BOM 行号）。"""

    __tablename__ = "impact_item"
    __table_args__ = (
        UniqueConstraint("ecn_id", "object_ref", name="uk_impact_ecn_ref"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ecn_id: Mapped[int] = mapped_column(Integer, ForeignKey("ecn.id"), nullable=False)
    object_type: Mapped[str] = mapped_column(String(32), nullable=False)
    object_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    evidence_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence_page: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_bom_row: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="agent")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now, nullable=False
    )


class Signoff(Base):
    """4. signoff：会签意见与留痕（append-only 历史表，每次会签动作一行）。"""

    __tablename__ = "signoff"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ecn_id: Mapped[int] = mapped_column(Integer, ForeignKey("ecn.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    approver: Mapped[str | None] = mapped_column(String(64), nullable=True)
    opinion: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    signed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now, nullable=False
    )


class ChangeLog(Base):
    """5. change_log：变更台账与换版记录。"""

    __tablename__ = "change_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ecn_id: Mapped[int] = mapped_column(Integer, ForeignKey("ecn.id"), nullable=False)
    action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    from_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    to_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    operator: Mapped[str | None] = mapped_column(String(64), nullable=True)
    workshop_notified: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class DocIndex(Base):
    """6. doc_index：RAG 元数据索引；原文入 Chroma，此处只存检索元数据。"""

    __tablename__ = "doc_index"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    page_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    part_no: Mapped[str] = mapped_column(String(64), nullable=False)
    doc_version: Mapped[str] = mapped_column(String(32), nullable=False)
    chunk_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    has_text_layer: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
