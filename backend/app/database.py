# -*- coding: utf-8 -*-
"""SQLAlchemy 2.x 数据库装配。

这里只创建 engine / session 工厂与声明基类，绝不在应用启动时建表或改动表结构；
6 张业务表由主调度的 DDL 产出。可选的建表脚本见 backend/init_db.py（默认不执行）。
"""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

# pool_pre_ping 规避 MySQL 连接超时；expire_on_commit=False 便于提交后继续读取对象
engine = create_engine(
    settings.db_url,
    pool_pre_ping=True,
    pool_recycle=3600,
    echo=False,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的声明基类。"""


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：每个请求一个会话，结束后关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
