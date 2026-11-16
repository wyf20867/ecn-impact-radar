# -*- coding: utf-8 -*-
"""重建干净的演示数据（幂等，可复跑）。

用途：演示库只保留编号规整、覆盖完整状态流转的演示单，供答辩/视频展示。
运行前须确保测试残留已迁走（见 16-D7-演示库清理与数据隔离.md）。

演示单设计：
  ECN-2026-0001  普通件  published  完整闭环（换版 A→B + 通知车间 + 人工发布）
  ECN-2026-0002  安全件  logged     四方齐签（质量本人签），台账登记，停 logged 不自动发布
  ECN-2026-0003  普通件  signed     四方齐签，待登记台账
  ECN-2026-0004  普通件  draft      草稿，可编辑

口径来源：db_schema.md 第 3 节状态机、第 5 节约束；
影响项依据一律用 doc_index 真实登记的 file_name + page_no（可回链，非占位）。

运行：
  uv run python docs/build_demo_data.py            # 重建/刷新演示数据（不清测试残留）
  uv run python docs/build_demo_data.py --reset    # 先清掉测试残留（验收跑脏后），再重建为干净演示库
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings  # noqa: E402
from urllib.parse import urlparse  # noqa: E402

import pymysql  # noqa: E402

u = urlparse(settings.db_url)
conn = pymysql.connect(
    host=u.hostname, user=u.username, password=u.password,
    database=u.path.lstrip("/"), charset="utf8mb4", autocommit=True,
)
cur = conn.cursor()

# 基线时间：固定一组合理时间线（2026-11-16），与真实运行无关，仅演示
BASE = datetime(2026, 11, 16, 9, 0, 0)


def ts(minutes: int) -> str:
    return (BASE + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")


# 真实可回链的依据（来自 doc_index）
EV_WI_A = ("WI-DEMO-PART-001-A.pdf", "P12")
EV_WI_B = ("WI-DEMO-PART-001-B.pdf", "P12")
EV_PC = ("PC-DEMO-PART-001-A.pdf", "P3")
EV_GL = ("GL-DEMO-PART-001-A.pdf", "P1")
EV_CN = ("CN-DEMO-PART-001-A2B.pdf", "P1")
EV_SAFETY = ("CN-DEMO-PART-002-SAFETY.pdf", "P1")
EV_WI003 = ("WI-DEMO-PART-003-A.pdf", "P7")

# 5 个演示账号
USERS = {
    "engineer1": "ENGINEER", "quality1": "QUALITY", "purchase1": "PURCHASE",
    "workshop1": "WORKSHOP", "admin1": "ADMIN",
}


def upsert_ecn(ecn_no, title, part_no, version, summary, safety, status, t0):
    cur.execute("SELECT id FROM ecn WHERE ecn_no=%s", (ecn_no,))
    row = cur.fetchone()
    if row:
        eid = row[0]
        cur.execute(
            "UPDATE ecn SET title=%s, part_no=%s, part_version=%s, summary=%s, "
            "safety_flag=%s, status=%s, created_by=%s, created_at=%s WHERE id=%s",
            (title, part_no, version, summary, safety, status, "engineer1", ts(t0), eid),
        )
        # 清空该单的旧关联（impact/signoff/change_log），按新口径重建
        for t in ("change_log", "signoff", "impact_item"):
            cur.execute(f"DELETE FROM {t} WHERE ecn_id=%s", (eid,))
    else:
        cur.execute(
            "INSERT INTO ecn (ecn_no,title,part_no,part_version,summary,safety_flag,status,created_by,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (ecn_no, title, part_no, version, summary, safety, status, "engineer1", ts(t0)),
        )
        eid = cur.lastrowid
    return eid


def add_impact(eid, obj_type, obj_ref, ev, item_status="confirmed", source="agent"):
    cur.execute(
        "INSERT INTO impact_item (ecn_id,object_type,object_ref,evidence_file,evidence_page,"
        "evidence_bom_row,source,status,updated_by,updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (eid, obj_type, obj_ref, ev[0], ev[1], "ROW-12" if obj_type == "BOM_NODE" else None,
         source, item_status, "engineer1", ts(20)),
    )


def add_signoff(eid, role, approver, t, status="approved", opinion="同意变更"):
    cur.execute(
        "INSERT INTO signoff (ecn_id,role,approver,opinion,status,signed_at) VALUES (%s,%s,%s,%s,%s,%s)",
        (eid, role, approver, opinion, status, ts(t)),
    )


def add_changelog(eid, action, operator, t, from_v=None, to_v=None, notified=0, published_at=None):
    cur.execute(
        "INSERT INTO change_log (ecn_id,action,from_version,to_version,operator,workshop_notified,created_at,published_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (eid, action, from_v, to_v, operator, notified, ts(t), ts(published_at) if published_at else None),
    )


SIGNOFF_ORDER = [("ENGINEER", "engineer1"), ("QUALITY", "quality1"),
                 ("PURCHASE", "purchase1"), ("WORKSHOP", "workshop1")]


def four_signs(eid, start=40, gap=5):
    for i, (role, user) in enumerate(SIGNOFF_ORDER):
        add_signoff(eid, role, user, start + i * gap)


def reset_test_pollution():
    """清掉测试脚本残留（验收跑脏后调用）。仅删除非白名单的 ECN 与测试账号。

    白名单：ECN-DEMO-% 与 ECN-2026-% 演示单；5 个演示账号。
    被删数据均已可经备份/归档恢复，故此处物理删除可逆。
    """
    cur.execute("SELECT id FROM ecn WHERE ecn_no NOT LIKE 'ECN-DEMO-%' AND ecn_no NOT LIKE 'ECN-2026-%'")
    ids = [r[0] for r in cur.fetchall()]
    if ids:
        ph = ",".join(["%s"] * len(ids))
        for t in ("change_log", "signoff", "impact_item"):
            cur.execute(f"DELETE FROM {t} WHERE ecn_id IN ({ph})", ids)
        cur.execute(f"DELETE FROM ecn WHERE id IN ({ph})", ids)
    cur.execute("DELETE FROM sys_user WHERE username LIKE 'smoke\\_%' OR username='testuser1'")
    print(f"=== reset：清理测试单 {len(ids)} 张 + 测试账号 ===")


if "--reset" in sys.argv:
    reset_test_pollution()

print("=== 重建演示数据 ===")

# 0001 普通件：完整闭环 → published
e1 = upsert_ecn("ECN-2026-0001", "密封圈材质变更（丁腈→氟橡胶）", "DEMO-PART-001", "A",
                "密封圈材质由丁腈橡胶变更为氟橡胶，需同步核对作业指导书装配扭矩与检具清单。",
                0, "published", 0)
add_impact(e1, "BOM_NODE", "DEMO-PART-001/A", EV_WI_A)
add_impact(e1, "WORK_INSTRUCTION", "WI-DEMO-PART-001-A", EV_WI_A)
add_impact(e1, "PROCESS_CARD", "PC-DEMO-PART-001-A", EV_PC)
add_impact(e1, "GAUGE_LIST", "GL-DEMO-PART-001-A", EV_GL)
add_changelog(e1, "提交会签", "engineer1", 30)
four_signs(e1, 40)
add_changelog(e1, "换版登记", "engineer1", 70, "A", "B", 1)
add_changelog(e1, "人工发布", "engineer1", 80, published_at=80)

# 0002 安全件：四方齐签 + 台账 → logged（不自动发布，演示红线）
e2 = upsert_ecn("ECN-2026-0002", "制动盘供应商切换（安全件）", "DEMO-PART-002", "A",
                "制动盘供应商切换，涉及安全件，质量部须本人签核后方可登记台账。",
                1, "logged", 100)
add_impact(e2, "BOM_NODE", "DEMO-PART-002/A", EV_SAFETY)
add_impact(e2, "WORK_INSTRUCTION", "WI-DEMO-PART-002-B", ("WI-DEMO-PART-002-B.pdf", "P8"))
add_changelog(e2, "提交会签", "engineer1", 130)
four_signs(e2, 140)  # 含质量 quality1 本人签
add_changelog(e2, "换版登记", "engineer1", 170, "A", "B", 1)
# 注意：无 published 事件，状态停 logged —— 红线「不自动发布」

# 0003 普通件：四方齐签 → signed（待登记台账）
e3 = upsert_ecn("ECN-2026-0003", "工序卡 OP70 焊接参数调整", "DEMO-PART-001", "A",
                "工序卡 OP70 焊接电流参数调整，核对工艺卡与作业指导书同步换版。",
                0, "signed", 200)
add_impact(e3, "BOM_NODE", "DEMO-PART-001/A", EV_CN)
add_impact(e3, "WORK_INSTRUCTION", "WI-DEMO-PART-001-A", EV_WI_A)
add_changelog(e3, "提交会签", "engineer1", 230)
four_signs(e3, 240)

# 0004 普通件：草稿 → draft（可编辑）
e4 = upsert_ecn("ECN-2026-0004", "通用装配 SOP 文案修订", "DEMO-PART-001", "A",
                "通用装配作业指导书文案修订，影响项待工艺员核对确认。",
                0, "draft", 300)
add_impact(e4, "WORK_INSTRUCTION", "SOP-GENERAL-ASSEMBLY", ("SOP-GENERAL-ASSEMBLY.pdf", "P5"),
           item_status="draft")

# 修正旧 3 张演示单的占位依据 → 真实可回链文件名
print("=== 修正旧演示单占位依据 ===")
cur.execute("SELECT id, ecn_no FROM ecn WHERE ecn_no LIKE 'ECN-DEMO-%'")
for eid, ecn_no in cur.fetchall():
    cur.execute("SELECT id, object_type, evidence_file FROM impact_item WHERE ecn_id=%s", (eid,))
    for iid, otype, old_ev in cur.fetchall():
        if old_ev and old_ev.startswith("WI_DEMO") or (old_ev and old_ev.startswith("PC_DEMO")):
            new_ev = {
                "BOM_NODE": EV_WI_A, "WORK_INSTRUCTION": EV_WI_A, "PROCESS_CARD": EV_PC,
            }.get(otype, EV_WI_A)
            cur.execute("UPDATE impact_item SET evidence_file=%s, evidence_page=%s WHERE id=%s",
                        (new_ev[0], new_ev[1], iid))
            print(f"  {ecn_no} {otype}: {old_ev} -> {new_ev[0]}/{new_ev[1]}")

print("=== 最终演示库 ===")
cur.execute("SELECT ecn_no, safety_flag, status FROM ecn ORDER BY ecn_no")
for r in cur.fetchall():
    print("  ", r)
cur.execute("SELECT COUNT(*) FROM impact_item"); print("影响项:", cur.fetchone()[0])
cur.execute("SELECT COUNT(*) FROM signoff"); print("会签留痕:", cur.fetchone()[0])
cur.execute("SELECT COUNT(*) FROM change_log"); print("台账事件:", cur.fetchone()[0])

cur.close(); conn.close()
print("完成。")
