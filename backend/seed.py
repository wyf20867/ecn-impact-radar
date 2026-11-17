# -*- coding: utf-8 -*-
"""演示数据脚本：全部为「本地复现用模拟数据」，与甲方真实数据无关。

运行：uv run python backend/seed.py
幂等：按唯一键（用户名 / ecn_no / (ecn_id, object_ref) / (ecn_id, role)）先查后插，
      重复运行不重复插入、不报唯一键错。

口径：演示数据的依据文件名 + 页码必须与 mcp_server/corpus/docs_data.py 及
      doc_index 登记一致，否则 /docs/preview 点不开；字段非空不等于依据可回链。
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import func

from app.constants import EcnStatus, ItemStatus, Role, SignoffStatus
from app.database import SessionLocal
from app.models import Ecn, ImpactItem, Signoff, SysUser
from app.security import hash_password

# 统一本地演示口令（仅本地复现用，非真实凭据）
DEMO_PASSWORD = "demo123456"

# 模拟账号：覆盖工艺员 / 质量 / 采购 / 车间，另加管理员（用于演示管理员不可代签）
USERS: list[tuple[str, str, str]] = [
    ("engineer1", Role.ENGINEER.value, "工艺员"),
    ("quality1", Role.QUALITY.value, "质量"),
    ("purchase1", Role.PURCHASE.value, "采购"),
    ("workshop1", Role.WORKSHOP.value, "车间"),
    ("admin1", Role.ADMIN.value, "管理员"),
]

# 三份模拟 ECN：普通件（完整闭环）、安全件（缺质量签被拦）、会签驳回（回流演示）。
# 影响项均带依据出处（文件名 + 页码），满足 D1 第 1 / 6 问 A 与 F-05 口径。
ECN_SPECS: list[dict[str, Any]] = [
    {
        "ecn_no": "ECN-2026-0101",
        "title": "本地复现用-普通件注塑工艺参数微调",
        "part_no": "B1-CAL-4821",
        "part_version": "A",
        "summary": "本地复现用模拟数据：普通件，演示从录入到发布的完整闭环。",
        "safety_flag": 0,
        "status": EcnStatus.DRAFT.value,
        "item_status": ItemStatus.DRAFT.value,
        "items": [
            ("BOM_NODE", "B1-CAL-4821/A", "WI-B1-CAL-4821-A.pdf", "P12", ""),
            ("WORK_INSTRUCTION", "WI-B1-CAL-4821-A", "WI-B1-CAL-4821-A.pdf", "P12-13", ""),
            ("PROCESS_CARD", "PC-B1-CAL-4821-A", "PC-B1-CAL-4821-A.pdf", "P3", ""),
        ],
        "signoffs": [
            (Role.ENGINEER.value, SignoffStatus.PENDING.value),
            (Role.QUALITY.value, SignoffStatus.PENDING.value),
            (Role.PURCHASE.value, SignoffStatus.PENDING.value),
            (Role.WORKSHOP.value, SignoffStatus.PENDING.value),
        ],
    },
    {
        "ecn_no": "ECN-2026-0102",
        "title": "本地复现用-安全件材料变更",
        "part_no": "B1-DSK-2350",
        "part_version": "B",
        "summary": "本地复现用模拟数据：安全件，仅预置 1 条待签占位，演示四方齐签前不得进入 signed；缺质量签的兜底拦截由 tests_rules.py 规则级验证。",
        "safety_flag": 1,
        "status": EcnStatus.PENDING.value,
        "item_status": ItemStatus.CONFIRMED.value,
        "items": [
            ("BOM_NODE", "B1-DSK-2350/B", "WI-B1-DSK-2350-B.pdf", "P8", ""),
            ("WORK_INSTRUCTION", "WI-B1-DSK-2350-B", "WI-B1-DSK-2350-B.pdf", "P8", ""),
        ],
        # 只放一条待签占位：演示单人 approve 后主单仍为 pending（S1 回归）；
        # 1008 兜底防线由 backend/tests_rules.py 做规则级验证
        "signoffs": [
            (Role.ENGINEER.value, SignoffStatus.PENDING.value),
        ],
    },
    {
        "ecn_no": "ECN-2026-0103",
        "title": "本地复现用-会签驳回示例",
        "part_no": "B1-CAP-4821",
        "part_version": "A",
        "summary": "本地复现用模拟数据：已提交待签，质量驳回后主单回草稿、清单回到可编辑。",
        "safety_flag": 0,
        "status": EcnStatus.PENDING.value,
        "item_status": ItemStatus.CONFIRMED.value,
        "items": [
            ("BOM_NODE", "B1-CAP-4821/A", "WI-B1-CAP-4821-A.pdf", "P7", ""),
            ("WORK_INSTRUCTION", "WI-B1-CAP-4821-A", "WI-B1-CAP-4821-A.pdf", "P7", ""),
        ],
        "signoffs": [
            (Role.QUALITY.value, SignoffStatus.PENDING.value),
        ],
    },
]


def main() -> None:
    """按唯一键先查后插，保证幂等。"""
    db = SessionLocal()
    counts = {"user": 0, "ecn": 0, "item": 0, "signoff": 0}
    try:
        # 1) 账号
        # ID 连续递增：显式取 max+1 分配，不依赖 AUTO_INCREMENT。
        # 历史测试账号反复增删会把自增序列顶到很高的空洞值，界面会出现 1、2、111 这类断层；
        # ID 是账号唯一且不可变的标识（只读展示、接口不提供修改），新增只往后追加。
        next_user_id = int(db.query(func.max(SysUser.id)).scalar() or 0) + 1
        for username, role, _label in USERS:
            if db.query(SysUser).filter(SysUser.username == username).first() is not None:
                continue
            db.add(
                SysUser(
                    id=next_user_id,
                    username=username,
                    password_hash=hash_password(DEMO_PASSWORD),
                    role=role,
                )
            )
            next_user_id += 1
            counts["user"] += 1
        db.flush()

        # 2) ECN + 影响项 + 会签
        for spec in ECN_SPECS:
            ecn = db.query(Ecn).filter(Ecn.ecn_no == spec["ecn_no"]).first()
            if ecn is None:
                ecn = Ecn(
                    ecn_no=spec["ecn_no"],
                    title=spec["title"],
                    part_no=spec["part_no"],
                    part_version=spec["part_version"],
                    summary=spec["summary"],
                    safety_flag=spec["safety_flag"],
                    status=spec["status"],
                    created_by="local-seed",
                )
                db.add(ecn)
                db.flush()  # 取自增 id 供外键使用
                counts["ecn"] += 1

            for obj_type, obj_ref, ev_file, ev_page, ev_row in spec["items"]:
                dup = (
                    db.query(ImpactItem)
                    .filter(
                        ImpactItem.ecn_id == ecn.id,
                        ImpactItem.object_ref == obj_ref,
                    )
                    .first()
                )
                if dup is not None:
                    continue
                db.add(
                    ImpactItem(
                        ecn_id=ecn.id,
                        object_type=obj_type,
                        object_ref=obj_ref,
                        evidence_file=ev_file,
                        evidence_page=ev_page,
                        evidence_bom_row=ev_row,
                        source="manual",
                        status=spec["item_status"],
                        updated_by="local-seed",
                    )
                )
                counts["item"] += 1

            for role, status in spec["signoffs"]:
                dup = (
                    db.query(Signoff)
                    .filter(Signoff.ecn_id == ecn.id, Signoff.role == role)
                    .first()
                )
                if dup is not None:
                    continue
                db.add(
                    Signoff(
                        ecn_id=ecn.id,
                        role=role,
                        approver=None,
                        opinion=None,
                        status=status,
                        signed_at=None,
                    )
                )
                counts["signoff"] += 1

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    print("=" * 64)
    print("本地复现用模拟数据（与甲方真实数据无关）")
    print(f"统一演示口令：{DEMO_PASSWORD}")
    print("账号：engineer1(工艺员) / quality1(质量) / purchase1(采购) / "
          "workshop1(车间) / admin1(管理员)")
    print("ECN：ECN-2026-0101 普通件(draft) / ECN-2026-0102 安全件(pending,四方齐签演示) / "
          "ECN-2026-0103 会签驳回(pending)")
    print("本次新增：用户 {user} / ECN {ecn} / 影响项 {item} / 会签 {signoff}".format(**counts))
    print("重复运行不会重复插入（按唯一键先查后插）。")
    print("=" * 64)


if __name__ == "__main__":
    main()
