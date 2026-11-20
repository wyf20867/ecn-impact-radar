# -*- coding: utf-8 -*-
"""D4 公共模块：复用后端规则、定义智能体共享数据结构与数据库会话。

架构护栏（本项目亮点）：智能体流水线与 D2 后端 REST 是两条入口，但共用同一套
6 张业务表与同一份 ``backend/app/rules.py``，不各建状态机。本文件把项目根
``backend/`` 加入 ``sys.path`` 后直接 import 后端规则与 ORM 映射，绝不复制规则逻辑。

数据库会话用独立 engine（READ COMMITTED）：MCP server 的 5 个写工具通过它自己的
连接提交，本会话需立即读到那些已提交的行，READ COMMITTED 可避免长事务快照遮住写入。
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

# —— 把项目根 backend/ 加入 sys.path，才能 ``from app.rules import ...`` ——
ROOT: Path = Path(__file__).resolve().parents[1]
BACKEND: Path = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.constants import (  # noqa: E402
    ECN_TRANSITIONS,
    REQUIRED_OBJECT_TYPES,
    SIGNOFF_ORDER,
    Code,
    EcnStatus,
    ItemStatus,
    ObjectType,
    Role,
    SignoffStatus,
)
from app.errors import BizError  # noqa: E402
from app.models import (  # noqa: E402
    ChangeLog,
    DocIndex,
    Ecn,
    ImpactItem,
    Signoff,
    SysUser,
)
from app.rules import (  # noqa: E402
    assert_quality_sign_for_logged,
    assert_submit_rules,
    assert_transition,
    assert_write_role,
    has_evidence,
    latest_effective_signoff,
)

# 连接串从环境变量 DB_URL 读取，缺省为本地复现环境业务库（与 mcp_server/config.py 一致）
DB_URL: str = os.environ.get(
    "DB_URL",
    "mysql+pymysql://root:root@127.0.0.1:3306/ecn_radar?charset=utf8mb4",
)

# 只做业务数据读写，绝不执行任何表结构变更；READ COMMITTED 保证跨连接写入立即可见
_engine = create_engine(
    DB_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
    echo=False,
    future=True,
    isolation_level="READ COMMITTED",
)
SessionFactory = sessionmaker(
    bind=_engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


def make_db() -> Session:
    """新建一个直连业务库的 SQLAlchemy 会话（由编排器统一创建、关闭）。"""
    return SessionFactory()


# 运行记录默认落点；可用环境变量或 RunLogger 参数改到别处
DEFAULT_RUNLOG_PATH: Path = ROOT / "docs" / "reports" / "d4_demo_run.jsonl"


@dataclass
class AgentResult:
    """单个智能体一次调用的返回。

    llm_mode 取值：``llm``（模型抽取成功）、``rule_fallback``（模型不可用/超时，
    回退确定性规则）、``not_used``（该智能体本来就不调用模型，纯规则决策）。
    """

    agent_id: str
    ok: bool
    payload: dict[str, Any] = field(default_factory=dict)
    writes: list[str] = field(default_factory=list)          # 写操作落点（表名.字段 可读描述）
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # MCP 工具调用摘要
    errors: list[str] = field(default_factory=list)
    llm_mode: str = "not_used"


@dataclass
class AgentRunLog:
    """api_spec 第 4 节：每个智能体每次调用都留 6 段运行记录。

    6 段＝任务判断 → 工具选择 → 调用参数 → 返回结果 → 写操作 → 失败处理。
    ``tool_names`` 额外记录本次真实调用的 MCP 工具名，供 selftest 统计工具覆盖面。
    ``tool_outcomes`` 以结构化形式记录逐次工具调用的真实返回码，避免只留自然语言
    描述而把失败写成成功；``ok`` 由返回码推导，供记录层独立核对。
    """

    agent_id: str
    task_judgement: str = ""
    tool_choice: str = ""
    call_args: dict[str, Any] = field(default_factory=dict)
    call_result: Any = ""
    writes: list[str] = field(default_factory=list)
    failure_handling: str = ""
    llm_mode: str = "not_used"
    tool_names: list[str] = field(default_factory=list)
    tool_outcomes: list[dict[str, Any]] = field(default_factory=list)
    seq: int = 0
    ts: str = ""

    @property
    def ok(self) -> bool:
        """结构化成功判定：所有已登记的工具调用返回码均为 0 才算成功。"""
        return all(c.get("code") == 0 for c in self.tool_outcomes)

    def to_dict(self) -> dict[str, Any]:
        """转成可写 JSONL 的字典；6 段用中文键，便于人工核对交付证据。"""
        return {
            "seq": self.seq,
            "ts": self.ts,
            "agent_id": self.agent_id,
            "llm_mode": self.llm_mode,
            "任务判断": self.task_judgement,
            "工具选择": self.tool_choice,
            "调用参数": self.call_args,
            "返回结果": self.call_result,
            "写操作": self.writes,
            "失败处理": self.failure_handling,
            "tool_names": self.tool_names,
            "tool_outcomes": self.tool_outcomes,
            "ok": self.ok,
        }


@dataclass
class RunContext:
    """编排器开一次 MCP session 后构造，传给每个智能体，避免各自拉起 server。

    ``tools`` 是 ``{name: BaseTool}``（by_name）；``db`` 是直连会话；
    ``runlog`` 是运行记录器；其余字段为流水线共享状态与人工确认配置。
    """

    tools: dict[str, Any]
    db: Session
    runlog: Any = None
    ecn_id: int | None = None
    ecn_no: str = ""
    part_no: str = ""
    part_version: str = ""
    title: str = ""
    confirmed_by: str | None = None      # 人工确认闸门：仅显式传入真实确认人才放行
    publish: bool = False                # 显式发布开关，默认 False（不自动发布）
    published_by: str | None = None      # 发布人，必须是 sys_user 真实用户
    safety_flag: int = 0
    use_llm: bool = True
    config: dict[str, Any] = field(default_factory=dict)


def record(ctx: RunContext, **kwargs: Any) -> None:
    """统一写一条运行记录；未挂 RunLogger（如单元调试）时静默跳过。"""
    if ctx.runlog is not None:
        ctx.runlog.log(AgentRunLog(**kwargs))
