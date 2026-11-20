# -*- coding: utf-8 -*-
"""MCP server 运行期配置与公共工具（只读装配，绝不改动表结构）。

数据库连串、路径、返回码、角色口径集中在此，供 server / ingest / selftest 复用；
角色值与 backend/app/constants.py 的 Role 枚举保持一致，避免两处口径分叉。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

# 数据库连接串：从环境变量 DB_URL 读取，缺省为本地复现环境业务库
DB_URL: str = os.environ.get(
    "DB_URL",
    "mysql+pymysql://root:root@127.0.0.1:3306/ecn_radar?charset=utf8mb4",
)

# 项目根目录（mcp_server/ 的上一级），保证脚本从任意 cwd 运行都定位一致
ROOT_DIR: Path = Path(__file__).resolve().parent.parent
# Chroma 持久化目录：运行期产物，已被 .gitignore 忽略
CHROMA_DIR: Path = ROOT_DIR / "data" / "chroma"
# 只读 PLM BOM 导出快照：源码内固定模拟数据，工具只读不写
BOM_SNAPSHOT: Path = Path(__file__).resolve().parent / "corpus" / "bom_snapshot.csv"
# 向量集合名（ingest 与 doc_search 共用）
COLLECTION_NAME: str = "ecn_radar_docs"

# 返回码：与 backend/app/constants.py 的 Code 对齐，工具统一返回 {code, msg, data}
CODE_OK: int = 0
CODE_NO_PERMISSION: int = 1002
CODE_INVALID_PARAM: int = 1003
CODE_NOT_FOUND: int = 1004
CODE_UNIQUE_CONFLICT: int = 1006
CODE_MISSING_EVIDENCE: int = 1007
CODE_MISSING_QUALITY_SIGN: int = 1008
CODE_INTERNAL: int = 1500

# 角色：与 backend/app/constants.py 的 Role 枚举完全一致（sys_user.role / signoff.role）
ROLE_ENGINEER: str = "ENGINEER"
ROLE_QUALITY: str = "QUALITY"
ROLE_PURCHASE: str = "PURCHASE"
ROLE_WORKSHOP: str = "WORKSHOP"
ROLE_ADMIN: str = "ADMIN"
VALID_ROLES: frozenset[str] = frozenset(
    {ROLE_ENGINEER, ROLE_QUALITY, ROLE_PURCHASE, ROLE_WORKSHOP, ROLE_ADMIN}
)

# 角色别名归一化：允许调用方传中文标签或小写英文，统一收敛到 sys_user.role 取值
ROLE_ALIASES: dict[str, str] = {
    "ENGINEER": ROLE_ENGINEER,
    "工艺": ROLE_ENGINEER,
    "工艺员": ROLE_ENGINEER,
    "QUALITY": ROLE_QUALITY,
    "质量": ROLE_QUALITY,
    "质量部": ROLE_QUALITY,
    "PURCHASE": ROLE_PURCHASE,
    "采购": ROLE_PURCHASE,
    "WORKSHOP": ROLE_WORKSHOP,
    "车间": ROLE_WORKSHOP,
    "ADMIN": ROLE_ADMIN,
    "管理员": ROLE_ADMIN,
}


def normalize_role(role: str) -> str | None:
    """把角色输入归一化为 sys_user.role 的标准值；非法输入返回 None。"""
    key = str(role or "").strip()
    return ROLE_ALIASES.get(key) or ROLE_ALIASES.get(key.upper())


# 智能体在人工确认前预写 draft 时使用的占位操作人：不对应 sys_user 账号，
# 仅作草稿归属标记，不获得写权限；真实写操作必须由具名工艺员触发。
AGENT_PLACEHOLDER_ACTORS: frozenset[str] = frozenset({"local-repro", "local-seed", "system"})


def check_write_actor(conn: Connection, actor: str | None) -> dict[str, Any] | None:
    """校验写工具的操作人是否具备写权限，返回 None 表示放行，否则返回统一错误。

    与 REST 写接口 deps.require_engineer / rules.assert_write_role 同一口径：
    具名操作人必须是 sys_user 中真实存在、角色为 ENGINEER 的本人，管理员与
    其它角色一律拒绝；占位操作人只用于人工确认前的 draft 预写，不代表真实授权。
    会签工具 signoff_submit 走各角色签自己那一栏的独立口径，不调用本函数。
    """
    name = str(actor or "").strip()
    if not name or name in AGENT_PLACEHOLDER_ACTORS:
        return None
    row = conn.execute(
        text("SELECT role FROM sys_user WHERE username = :u"), {"u": name}
    ).first()
    if row is None:
        return err(CODE_NO_PERMISSION, "操作人不是 sys_user 中的真实用户", {"actor": name})
    if str(row[0] or "").strip().upper() != ROLE_ENGINEER:
        return err(
            CODE_NO_PERMISSION,
            "写操作仅工艺员本人可执行，其余角色只读 / 会签",
            {"actor": name, "role": str(row[0] or "")},
        )
    return None


def has_evidence(file_name: str | None, page: str | None) -> bool:
    """依据出处唯一口径：文件名 + 页码均非空才算有效依据。

    D1 第 1 / 6 问 A：BOM 行号仅作补充定位，不单独构成依据；
    与 backend/app/rules.py:has_evidence 保持一致。
    """
    return bool(file_name and str(file_name).strip()) and bool(page and str(page).strip())


_engine: Engine | None = None


def get_engine() -> Engine:
    """单例 engine（惰性建连）；绝不在此建表、改表或执行任何结构变更。"""
    global _engine
    if _engine is None:
        _engine = create_engine(
            DB_URL,
            pool_pre_ping=True,
            pool_recycle=3600,
            echo=False,
            future=True,
        )
    return _engine


def ok(data: Any, msg: str = "ok") -> dict[str, Any]:
    """构造统一成功返回。"""
    return {"code": CODE_OK, "msg": msg, "data": data}


def err(code: int, msg: str, data: Any = None) -> dict[str, Any]:
    """构造统一失败返回。"""
    return {"code": code, "msg": msg, "data": data if data is not None else {}}


def run_read(conn: Connection | None, work: Any) -> dict[str, Any]:
    """读路径连接管理：传入连接则复用（事务由调用方掌控），否则新开只读连接。"""
    if conn is not None:
        return work(conn)
    with get_engine().connect() as c:
        return work(c)


def run_write(conn: Connection | None, work: Any) -> dict[str, Any]:
    """写路径连接管理：传入连接则复用且不提交（便于 selftest 回滚），否则独立事务自动提交。"""
    if conn is not None:
        return work(conn)
    with get_engine().begin() as c:
        return work(c)
