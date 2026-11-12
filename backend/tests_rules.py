# -*- coding: utf-8 -*-
"""规则级回归：assert_quality_sign_for_logged 的 1008 硬校验（G3）。

不依赖 HTTP 服务；用 SQLAlchemy 真实 session 连库，在一个事务里构造数据，
断言后整体 rollback，不向 6 张表写入任何持久数据。

运行（从项目根，需数据库可用）：
    uv run python backend/tests_rules.py
"""
from __future__ import annotations

import uuid

from app.constants import Code, EcnStatus, Role, SignoffStatus
from app.database import SessionLocal
from app.errors import BizError
from app.models import Ecn, Signoff, SysUser
from app.rules import assert_quality_sign_for_logged

_pass = 0
_fail = 0


def check(name: str, cond: bool, extra: str = "") -> None:
    """打印单条断言结果并累计计数。"""
    global _pass, _fail
    if cond:
        _pass += 1
        print(f"[PASS] {name}")
    else:
        _fail += 1
        print(f"[FAIL] {name} :: {extra}")


def _new_ecn(ecn_no: str) -> Ecn:
    """构造一份安全件、状态 signed 的 ECN（尚未登记台账）。"""
    return Ecn(
        ecn_no=ecn_no,
        title="规则级测试-安全件",
        part_no="P-RULES",
        part_version="A",
        safety_flag=1,
        status=EcnStatus.SIGNED.value,
        created_by="tests_rules",
    )


def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    db = SessionLocal()
    try:
        # 真实质量部用户（事务内插入，flush 后同 session 可查；结束整体回滚）
        q_user = SysUser(
            username=f"rules_quality_{suffix}",
            password_hash="not-a-real-hash",
            role=Role.QUALITY.value,
        )
        db.add(q_user)
        db.flush()

        # Case 1：安全件 + signed，但无任何质量签 -> 抛 1008
        ecn_a = _new_ecn(f"RULES-A-{suffix}")
        db.add(ecn_a)
        db.flush()
        try:
            assert_quality_sign_for_logged(db, ecn_a)
            check("Case1 安全件无质量签 -> 抛 1008", False, "未抛异常")
        except BizError as exc:
            check("Case1 安全件无质量签 -> 抛 1008",
                  exc.code == Code.MISSING_QUALITY_SIGN, f"code={exc.code}")

        # Case 2：approver 为真实质量部用户的 approved 记录 -> 不抛
        ecn_b = _new_ecn(f"RULES-B-{suffix}")
        db.add(ecn_b)
        db.flush()
        db.add(Signoff(
            ecn_id=ecn_b.id,
            role=Role.QUALITY.value,
            approver=q_user.username,
            opinion="同意",
            status=SignoffStatus.APPROVED.value,
        ))
        db.flush()
        try:
            assert_quality_sign_for_logged(db, ecn_b)
            check("Case2 真实质量签 approved -> 不抛 1008", True)
        except BizError as exc:
            check("Case2 真实质量签 approved -> 不抛 1008", False,
                  f"意外抛出 code={exc.code}")

        # Case 3（强化 G3）：approved 但 approver 是伪造 / 不在 sys_user -> 仍抛 1008
        ecn_c = _new_ecn(f"RULES-C-{suffix}")
        db.add(ecn_c)
        db.flush()
        db.add(Signoff(
            ecn_id=ecn_c.id,
            role=Role.QUALITY.value,
            approver="ghost_not_in_sys_user",
            opinion="伪造签",
            status=SignoffStatus.APPROVED.value,
        ))
        db.flush()
        try:
            assert_quality_sign_for_logged(db, ecn_c)
            check("Case3 伪造 approver 的 approved -> 抛 1008", False, "未抛异常")
        except BizError as exc:
            check("Case3 伪造 approver 的 approved -> 抛 1008",
                  exc.code == Code.MISSING_QUALITY_SIGN, f"code={exc.code}")
    finally:
        # 事务回滚：以上构造的用户 / ECN / signoff 均不持久化
        db.rollback()
        db.close()

    print("-" * 64)
    print(f"规则级结果：PASS {_pass} / FAIL {_fail}")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
