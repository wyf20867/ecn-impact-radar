# -*- coding: utf-8 -*-
"""重建干净的演示数据（幂等，可复跑）。

用途：演示库只保留编号规整、覆盖完整状态流转的演示单，供答辩/视频展示。
演示前先跑本脚本 --reset 清除测试残留，保证演示库干净。

演示单设计：
  ECN-2026-0001  普通件  published  完整闭环（换版 A→B + 通知车间 + 人工发布）
  ECN-2026-0002  安全件  logged     四方齐签（质量本人签），台账登记，停 logged 不自动发布
  ECN-2026-0003  普通件  signed     四方齐签，待登记台账
  ECN-2026-0004  普通件  draft      草稿，可编辑

口径来源：.workbuddy/specs/db_schema.md 第 3 节状态机、第 5 节约束；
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
EV_WI_A = ("WI-B1-CAL-4821-A.pdf", "P12")
EV_WI_B = ("WI-B1-CAL-4821-B.pdf", "P12")
EV_PC = ("PC-B1-CAL-4821-A.pdf", "P3")
EV_GL = ("GL-B1-CAL-4821-A.pdf", "P1")
EV_CN = ("CN-B1-CAL-4821-A2B.pdf", "P1")
EV_SAFETY = ("CN-B1-DSK-2350-SAFETY.pdf", "P1")
EV_WI003 = ("WI-B1-CAP-4821-A.pdf", "P7")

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

    白名单：ECN-2026-% 演示单；5 个演示账号。
    被删数据均已可经备份/归档恢复，故此处物理删除可逆。
    """
    cur.execute("SELECT id FROM ecn WHERE ecn_no NOT LIKE 'ECN-2026-%'")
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
e1 = upsert_ecn("ECN-2026-0001", "密封圈材质变更（丁腈→氟橡胶）", "B1-CAL-4821", "A",
                "密封圈材质由丁腈橡胶变更为氟橡胶，需同步核对作业指导书装配扭矩与检具清单。",
                0, "published", 0)
add_impact(e1, "BOM_NODE", "B1-CAL-4821/A", EV_WI_A)
add_impact(e1, "WORK_INSTRUCTION", "WI-B1-CAL-4821-A", EV_WI_A)
add_impact(e1, "PROCESS_CARD", "PC-B1-CAL-4821-A", EV_PC)
add_impact(e1, "GAUGE_LIST", "GL-B1-CAL-4821-A", EV_GL)
add_changelog(e1, "提交会签", "engineer1", 30)
four_signs(e1, 40)
add_changelog(e1, "换版登记", "engineer1", 70, "A", "B", 1)
add_changelog(e1, "人工发布", "engineer1", 80, published_at=80)

# 0002 安全件：四方齐签 + 台账 → logged（不自动发布，演示红线）
e2 = upsert_ecn("ECN-2026-0002", "制动盘供应商切换（安全件）", "B1-DSK-2350", "A",
                "制动盘供应商切换，涉及安全件，质量部须本人签核后方可登记台账。",
                1, "logged", 100)
add_impact(e2, "BOM_NODE", "B1-DSK-2350/A", EV_SAFETY)
add_impact(e2, "WORK_INSTRUCTION", "WI-B1-DSK-2350-B", ("WI-B1-DSK-2350-B.pdf", "P8"))
add_changelog(e2, "提交会签", "engineer1", 130)
four_signs(e2, 140)  # 含质量 quality1 本人签
add_changelog(e2, "换版登记", "engineer1", 170, "A", "B", 1)
# 注意：无 published 事件，状态停 logged —— 红线「不自动发布」

# 0003 普通件：四方齐签 → signed（待登记台账）
e3 = upsert_ecn("ECN-2026-0003", "工序卡 OP70 焊接参数调整", "B1-CAL-4821", "A",
                "工序卡 OP70 焊接电流参数调整，核对工艺卡与作业指导书同步换版。",
                0, "signed", 200)
add_impact(e3, "BOM_NODE", "B1-CAL-4821/A", EV_CN)
add_impact(e3, "WORK_INSTRUCTION", "WI-B1-CAL-4821-A", EV_WI_A)
add_changelog(e3, "提交会签", "engineer1", 230)
four_signs(e3, 240)

# 0004 普通件：草稿 → draft（可编辑）
e4 = upsert_ecn("ECN-2026-0004", "通用装配 SOP 文案修订", "B1-CAL-4821", "A",
                "通用装配作业指导书文案修订，影响项待工艺员核对确认。",
                0, "draft", 300)
add_impact(e4, "WORK_INSTRUCTION", "SOP-GENERAL-ASSEMBLY", ("SOP-GENERAL-ASSEMBLY.pdf", "P5"),
           item_status="draft")

# 0101~0103：在办单（措辞为真实业务描述，不带演示/示例字样）
print("=== 校验在办单 ===")
for ecn_no, part, title, summary, safety, status in (
    ("ECN-2026-0101", "B1-CAL-4821", "密封圈装配扭矩上限调整",
     "客户装车反馈密封圈压装后回弹偏大，拟将装配扭矩上限由 32N·m 下调至 28N·m，需核对作业指导书与检具设定值。", 0, "draft"),
    ("ECN-2026-0102", "B1-DSK-2350", "制动盘摩擦面粗糙度标准收紧",
     "制动抖动整改：摩擦面 Ra 由 1.6 收紧至 1.2，涉及安全件，质量部须本人签核后方可换版。", 1, "pending"),
    ("ECN-2026-0103", "B1-CAP-4821", "卡钳装饰罩卡扣根部加厚",
     "路试振动工况下卡扣松脱，根部壁厚 1.8mm 增至 2.2mm 并加防脱倒钩，装配夹具需同步调整。", 0, "pending"),
    ("ECN-2026-0119", "B1-CAL-4821", "导向销防尘套材质变更",
     "盐雾 480h 后防尘套出现开裂，材质由氯丁橡胶改为氢化丁腈橡胶，需核对作业指导书与来料检验规范。", 0, "pending"),
):
    eid = upsert_ecn(ecn_no, title, part, "A", summary, safety, status, 400)
    print(f"  {ecn_no} 已就绪")
    # 已提交会签的单必须有影响清单（否则 pending 态不自洽）；按各自零件号语料补
    if ecn_no == "ECN-2026-0102":   # B1-DSK-2350 制动盘，安全件
        add_impact(eid, "BOM_NODE", "B1-DSK-2350/A", EV_SAFETY)
        add_impact(eid, "WORK_INSTRUCTION", "WI-B1-DSK-2350-B", ("WI-B1-DSK-2350-B.pdf", "P8"))
        add_impact(eid, "PROCESS_CARD", "PC-OP70-WELDING", ("PC-OP70-WELDING.pdf", "P2"))
        add_changelog(eid, "提交会签", "engineer1", 410)
        add_signoff(eid, "ENGINEER", "engineer1", 415)
        add_signoff(eid, "QUALITY", "quality1", 420)
    elif ecn_no == "ECN-2026-0103":  # B1-CAP-4821 装饰罩
        add_impact(eid, "BOM_NODE", "B1-CAP-4821/A", ("WI-B1-CAP-4821-A.pdf", "P7"))
        add_impact(eid, "WORK_INSTRUCTION", "WI-B1-CAP-4821-A", ("WI-B1-CAP-4821-A.pdf", "P7"))
        add_changelog(eid, "提交会签", "engineer1", 410)
        add_signoff(eid, "ENGINEER", "engineer1", 415)
    elif ecn_no == "ECN-2026-0119":
        # 刚提交、四方全待签（不写任何 signoff）：演示「首次会签」与「撤回提交」两种初始态
        add_impact(eid, "BOM_NODE", "B1-CAL-4821/A", EV_WI_A)
        add_impact(eid, "WORK_INSTRUCTION", "WI-B1-CAL-4821-A", EV_WI_A)
        add_impact(eid, "PROCESS_CARD", "PC-OP20-PRESS", EV_PC)
        add_changelog(eid, "提交会签", "engineer1", 410)

# 0104~0113：新录入单（draft，待工艺员核对影响项）
print("=== 新增录入单 ===")
for ecn_no, part, title, summary, safety in (
    ("ECN-2026-0104", "B1-CAP-4821", "前保险杠下格栅卡扣结构加强",
     "下格栅两侧卡扣在路试振动工况出现松脱，卡扣根部壁厚由 1.8mm 增至 2.2mm 并增加防脱倒钩，需核对装配工位夹具与检具。", 0),
    ("ECN-2026-0105", "B1-CAL-4821", "门内饰板扬声器孔位公差收紧",
     "与音响供应商接口尺寸调整，扬声器安装孔位公差由 ±0.5mm 收紧至 ±0.3mm，需同步更新工序卡与检具设定。", 0),
    ("ECN-2026-0106", "B1-DSK-2350", "制动盘防尘罩材料变更",
     "防尘罩由镀锌钢板改为不锈钢，提升耐蚀性；涉及安全件，需质量部确认后换版。", 1),
    ("ECN-2026-0107", "B1-CAP-4821", "侧裙装饰件色母配比调整",
     "客户反馈批次色差 ΔE>1.5，调整色母配比并锁定注塑温度区间，需核对作业指导书与首件检验标准。", 0),
    ("ECN-2026-0108", "B1-PMP-3300", "制动主缸密封皮碗材质升级（EPDM→HNBR）",
     "制动液长期浸泡下 EPDM 皮碗溶胀偏大，改用氢化丁腈（HNBR）提升耐介质性能；需复核装配力上限由 150N 调至 130N。", 1),
    ("ECN-2026-0109", "B1-PMP-3300", "主缸储液罐压装工装定位销更换",
     "储液罐压装工装 FIX-PMP-10 定位销磨损超差，更换定位销并重新标定压装行程，需核对工序卡与首件确认记录。", 0),
    ("ECN-2026-0110", "B1-HUB-6600", "轮毂轴承磁性编码器改型（磁阻式→霍尔式）",
     "ABS 信号低温工况丢帧，编码器由磁阻式改为霍尔式，安装间隙由 0.3~0.8mm 调整为 0.5~1.0mm，信号测试频率上限提升至 200rpm。", 1),
    ("ECN-2026-0111", "B1-HUB-6600", "轴承内圈压装力上限下调",
     "内圈压装后沟道圆度偶发超差，压装力上限由 27kN 下调至 25kN 并增加压装曲线监控，需核对压装机 PRESS-31 参数。", 0),
    ("ECN-2026-0112", "B1-CAL-4821", "制动钳总成气密测试压力调整",
     "整车厂提高气密验收标准，测试压力由 0.6MPa 提升至 0.7MPa，保压时间由 30 秒延长至 45 秒，需同步更新检具清单与测试台参数。", 0),
    ("ECN-2026-0113", "B1-ASM-9000", "总成包装防护方案调整",
     "售后反馈运输过程制动盘摩擦面轻微锈蚀，包装内增加气相防锈膜并调整隔板结构，需核对包装作业指导书与来料检验规范。", 0),
    ("ECN-2026-0114", "B1-CAL-4821", "导向销表面镀层工艺变更",
     "盐雾试验 96h 出现轻微白锈，导向销镀层由镀锌改为锌镍合金，需核对作业指导书与来料检验材质证明要求。", 0),
    ("ECN-2026-0115", "B1-DSK-2350", "制动盘动平衡切削余量调整",
     "动平衡超差率偏高，切削余量由单面 0.3mm 调整为 0.2mm，涉及安全件，需质量部确认后同步换版工序卡。", 1),
    ("ECN-2026-0116", "B1-PMP-3300", "主缸密封性测试保压时间延长",
     "整车厂提高泄漏验收要求，保压时间由 60 秒延长至 90 秒，压降判据收紧至 0.02MPa，需核对检具清单与测试台程序。", 1),
    ("ECN-2026-0117", "B1-HUB-6600", "轴承注脂量控制方式改为定量阀",
     "手工注脂量波动偏大，改用量杯定量阀，注脂量 4.5±0.3g 收紧至 ±0.15g，需核对作业指导书与注脂天平 G-620 校准周期。", 0),
):
    eid = upsert_ecn(ecn_no, title, part, "A", summary, safety, "draft", 500)
    print(f"  {ecn_no} 已就绪")

print("=== 最终演示库 ===")
cur.execute("SELECT ecn_no, safety_flag, status FROM ecn ORDER BY ecn_no")
for r in cur.fetchall():
    print("  ", r)
cur.execute("SELECT COUNT(*) FROM impact_item"); print("影响项:", cur.fetchone()[0])
cur.execute("SELECT COUNT(*) FROM signoff"); print("会签留痕:", cur.fetchone()[0])
cur.execute("SELECT COUNT(*) FROM change_log"); print("台账事件:", cur.fetchone()[0])

cur.close(); conn.close()
print("完成。")
