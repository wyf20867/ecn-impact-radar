# -*- coding: utf-8 -*-
"""业务枚举、状态机与错误码常量。集中定义，路由 / 规则 / 模型共用，避免散落魔数。"""
from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    """角色枚举：ENGINEER 工艺员 / QUALITY 质量 / PURCHASE 采购 / WORKSHOP 车间 / ADMIN 管理员。"""

    ENGINEER = "ENGINEER"
    QUALITY = "QUALITY"
    PURCHASE = "PURCHASE"
    WORKSHOP = "WORKSHOP"
    ADMIN = "ADMIN"


# 会签顺序（D1 第 9 问 A）：工艺 → 质量 → 采购 → 车间。
# D2 仅做软校验（返回顺序提示，不阻断），顺序的强约束由 D4 智能体强化。
SIGNOFF_ORDER: tuple[Role, ...] = (
    Role.ENGINEER,
    Role.QUALITY,
    Role.PURCHASE,
    Role.WORKSHOP,
)


class EcnStatus(str, Enum):
    DRAFT = "draft"
    PENDING = "pending"
    SIGNED = "signed"
    LOGGED = "logged"
    PUBLISHED = "published"


# ECN 状态机合法跃迁表：任何不在此表内的跃迁一律拒绝（验收 F-05）。
# 驳回回流 pending -> draft；发布 logged -> published 只能由登录用户显式调用接口触发。
ECN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    EcnStatus.DRAFT.value: (EcnStatus.PENDING.value,),
    EcnStatus.PENDING.value: (EcnStatus.SIGNED.value, EcnStatus.DRAFT.value),
    # signed → pending：签字人签错时本人撤回自己的确认（写 append-only rejected 留痕），回到会签中重签；
    # 已登记台账（logged）及之后仍锁定，纠错必须在登记前完成。
    EcnStatus.SIGNED.value: (EcnStatus.LOGGED.value, EcnStatus.PENDING.value, EcnStatus.DRAFT.value),
    EcnStatus.LOGGED.value: (EcnStatus.PUBLISHED.value,),
    EcnStatus.PUBLISHED.value: (),
}


class ItemStatus(str, Enum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    SIGNED = "signed"
    REJECTED = "rejected"


class SignoffStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"      # 真正驳回：退回工艺员重算清单
    WITHDRAWN = "withdrawn"    # 本人撤回确认：不动清单、不影响其他人，可立即重签


class ObjectType(str, Enum):
    """影响对象类型。D1 第 5 问 B：BOM 节点 + 作业指导书必须列。"""

    BOM_NODE = "BOM_NODE"                  # BOM 节点（必列）
    WORK_INSTRUCTION = "WORK_INSTRUCTION"  # 作业指导书（必列）
    PROCESS_CARD = "PROCESS_CARD"          # 工序卡（列了更好）
    GAUGE_LIST = "GAUGE_LIST"              # 检具清单（列了更好，字段名与 .workbuddy/specs/db_schema.sql 一致）


# 提交会签必须出现的两类影响对象（对应「去年两次漏列作业指导书」事故）
REQUIRED_OBJECT_TYPES: tuple[str, ...] = (
    ObjectType.BOM_NODE.value,
    ObjectType.WORK_INSTRUCTION.value,
)


class Code:
    """业务错误码：非 0 表示业务失败，配合 HTTP 状态码返回。"""

    OK = 0
    NOT_LOGIN = 1001             # 未登录 / 登录失效
    NO_PERMISSION = 1002         # 无权限 / 越权
    INVALID_PARAM = 1003         # 参数非法
    NOT_FOUND = 1004             # 不存在
    ILLEGAL_STATUS = 1005        # 状态非法（非法跃迁等）
    UNIQUE_CONFLICT = 1006       # 唯一冲突
    MISSING_EVIDENCE = 1007      # 缺依据出处
    MISSING_QUALITY_SIGN = 1008  # 缺质量签
    INTERNAL = 1500              # 服务内部错误（兜底 500，不再复用 1003）
