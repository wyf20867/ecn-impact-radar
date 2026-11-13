# -*- coding: utf-8 -*-
"""D3 自检：不依赖 MCP client、不启动常驻服务，直接 import 5 个普通函数逐个调用。

写操作全部在单个事务里完成并回滚；演示用户 / 演示 ECN 明确标注「本地复现用模拟数据」，
只做 INSERT / SELECT，绝不删表、清表或改动表结构。运行前先幂等入库准备 RAG 语料
（doc_index 元数据与 Chroma 向量属运行期产物，ingest.py 本身即负责写入）。

结尾打印 PASS x / FAIL y，任一失败退出码非 0。
"""
from __future__ import annotations

import sys
import traceback
from typing import Any

from sqlalchemy import text

# 双模式导入：既支持 `import mcp_server.selftest`，也支持脚本直接运行
try:
    from . import config, ingest, server
except ImportError:  # uv run python mcp_server/selftest.py
    import config
    import ingest
    import server

PASS: int = 0
FAIL: int = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    """累加通过 / 失败计数并逐条打印。"""
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[PASS] {name} {detail}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


def brief(ret: dict[str, Any]) -> str:
    """把工具返回压成一行摘要，便于逐个打印而不刷屏。"""
    data = ret.get("data") or {}
    parts = [f"code={ret.get('code')}", f"msg={ret.get('msg')}"]
    for key in ("candidate_count", "returned", "batch_rejected", "inserted", "skipped", "rejected", "status", "baseline_event"):
        if key in data:
            val = data[key]
            parts.append(f"{key}={len(val) if isinstance(val, list) else val}")
    return " ".join(parts)


def main() -> int:
    # PASS / FAIL 为模块级计数；此处声明 global，避免 except 内赋值后结尾读取未绑定
    global PASS, FAIL
    # 0) 幂等准备 RAG 语料：写 doc_index 元数据与 Chroma 向量（运行期产物，非业务写）
    try:
        stats = ingest.ingest(verbose=False)
        print(f"[准备] ingest 幂等入库：{stats}")
    except Exception:
        FAIL += 1
        traceback.print_exc()
        print("[FAIL] ingest 准备失败（检查 MySQL 连接与 DB_URL）")
        print(f"PASS {PASS} / FAIL {FAIL}")
        return 1

    engine = config.get_engine()
    conn = engine.connect()
    trans = conn.begin()
    try:
        # 演示账号与演示 ECN：全部标注为本地复现用模拟数据，事务结束统一回滚
        conn.execute(
            text(
                "INSERT INTO sys_user (username, password_hash, role) VALUES "
                "('SELFTEST-Q', '本地复现用模拟数据-占位哈希', 'QUALITY'), "
                "('SELFTEST-E', '本地复现用模拟数据-占位哈希', 'ENGINEER'), "
                "('SELFTEST-P', '本地复现用模拟数据-占位哈希', 'PURCHASE'), "
                "('SELFTEST-W', '本地复现用模拟数据-占位哈希', 'WORKSHOP'), "
                "('SELFTEST-A', '本地复现用模拟数据-占位哈希', 'ADMIN')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO ecn "
                "(ecn_no, title, part_no, part_version, summary, safety_flag, status, created_by) VALUES "
                "('ECN-SELFTEST-ORD', '本地复现用模拟数据-普通件自检', 'DEMO-PART-001', 'A', '自检用', 0, 'draft', 'SELFTEST-E'), "
                "('ECN-SELFTEST-SAFE', '本地复现用模拟数据-安全件自检', 'DEMO-PART-002', 'B', '自检用', 1, 'draft', 'SELFTEST-E')"
            )
        )
        ord_id = int(
            conn.execute(
                text("SELECT id FROM ecn WHERE ecn_no = 'ECN-SELFTEST-ORD'")
            ).scalar()
        )
        safe_id = int(
            conn.execute(
                text("SELECT id FROM ecn WHERE ecn_no = 'ECN-SELFTEST-SAFE'")
            ).scalar()
        )

        # ---- 工具 1：bom_neighborhood_query ----
        r1 = server.bom_neighborhood_query("DEMO-PART-001", "A", 2, conn=conn)
        print(f"[调用 1/5] bom_neighborhood_query -> {brief(r1)}")
        cands = r1["data"]["candidates"]
        types = {c["object_type"] for c in cands}
        check(
            "bom_neighborhood_query 返回候选",
            r1["code"] == 0 and len(cands) > 0,
            f"count={len(cands)}",
        )
        check(
            "BOM 节点与作业指导书必须列",
            {"BOM_NODE", "WORK_INSTRUCTION"} <= types,
            f"types={sorted(types)}",
        )

        # ---- 工具 2：doc_search（用独立连接读，避免与未提交事务的可见性耦合）----
        r2 = server.doc_search("作业指导书 密封圈 装配扭矩", "DEMO-PART-001", 5)
        print(f"[调用 2/5] doc_search -> {brief(r2)}")
        hits = r2["data"]["hits"]
        check(
            "doc_search 有命中",
            r2["code"] == 0 and len(hits) > 0,
            f"hits={len(hits)}",
        )
        # 硬性断言：每条命中都必须有非空 file_name 与 page
        check(
            "doc_search 每条结果 file_name 与 page 非空",
            all(bool(h["file_name"]) and bool(h["page"]) for h in hits),
            f"checked={len(hits)}",
        )

        # ---- 工具 3：impact_item_write（无依据整批拒绝）----
        bad_items = [
            {
                "object_type": "BOM_NODE",
                "object_ref": "DEMO-PART-001-01",
                "evidence_file": "WI-DEMO-PART-001-A.pdf",
                "evidence_page": "P12",
            },
            {
                "object_type": "WORK_INSTRUCTION",
                "object_ref": "无依据项-不得进待签清单",
                "evidence_file": "",
                "evidence_page": "",
            },
        ]
        r3 = server.impact_item_write(ord_id, bad_items, conn=conn)
        print(f"[调用 3/5] impact_item_write(无依据批) -> {brief(r3)}")
        check(
            "无依据的影响项被拒",
            r3["code"] != 0
            and r3["data"]["batch_rejected"]
            and len(r3["data"]["rejected"]) >= 1,
            f"rejected={len(r3['data']['rejected'])}",
        )
        rows_after_reject = int(
            conn.execute(
                text("SELECT COUNT(*) FROM impact_item WHERE ecn_id = :e"),
                {"e": ord_id},
            ).scalar()
        )
        check(
            "整批拒绝后未写入任何行",
            rows_after_reject == 0,
            f"rows={rows_after_reject}",
        )

        good_items = [
            {
                "object_type": "BOM_NODE",
                "object_ref": "DEMO-PART-001-01",
                "evidence_file": "WI-DEMO-PART-001-A.pdf",
                "evidence_page": "P12",
            },
            {
                "object_type": "WORK_INSTRUCTION",
                "object_ref": "WI-DEMO-PART-001-A.pdf",
                "evidence_file": "WI-DEMO-PART-001-A.pdf",
                "evidence_page": "P12-13",
            },
        ]
        r4 = server.impact_item_write(ord_id, good_items, conn=conn)
        print(f"[调用 3/5] impact_item_write(合法批) -> {brief(r4)}")
        check(
            "合法影响项写入 draft",
            r4["code"] == 0 and len(r4["data"]["inserted"]) == 2,
            f"inserted={len(r4['data']['inserted'])}",
        )

        # ---- 工具 4：signoff_submit（红线分层：工具层只拦代签 / 假签，安全件不排他）----
        r5 = server.signoff_submit(
            ord_id, "ADMIN", "SELFTEST-A", "管理员代签尝试", "确认", conn=conn
        )
        print(f"[调用 4/5] signoff_submit(管理员角色) -> {brief(r5)}")
        check("管理员代签被拒", r5["code"] != 0, f"code={r5['code']}")

        r6 = server.signoff_submit(
            ord_id, "QUALITY", "SELFTEST-A", "管理员冒充质量签", "确认", conn=conn
        )
        print(f"[调用 4/5] signoff_submit(角色不匹配) -> {brief(r6)}")
        check("管理员冒充质量签被拒", r6["code"] != 0, f"code={r6['code']}")

        # 安全件非质量角色可正常会签：工具层不因安全件排他拒绝其它角色
        r7 = server.signoff_submit(
            safe_id, "ENGINEER", "SELFTEST-E", "安全件工艺会签", "确认", conn=conn
        )
        print(f"[调用 4/5] signoff_submit(安全件非质量) -> {brief(r7)}")
        check(
            "安全件非质量角色可正常会签",
            r7["code"] == 0
            and r7["data"].get("safety_flag") == 1
            and r7["data"].get("append_only") is True,
            f"code={r7['code']} safety_flag={r7['data'].get('safety_flag')} "
            f"append_only={r7['data'].get('append_only')}",
        )

        # 质量部本人签通过：必要条件仍在，由状态机层进入台账前兜底判定
        r8 = server.signoff_submit(
            safe_id, "QUALITY", "SELFTEST-Q", "质量部本人确认", "确认", conn=conn
        )
        print(f"[调用 4/5] signoff_submit(安全件质量本人) -> {brief(r8)}")
        check("安全件质量部本人签通过", r8["code"] == 0, f"id={r8['data'].get('id')}")

        # 新增回归：安全件四方齐签可走通——四角色各追加一行 approved，行数各增 1
        safe_before = int(
            conn.execute(
                text("SELECT COUNT(*) FROM signoff WHERE ecn_id = :e"),
                {"e": safe_id},
            ).scalar()
        )
        # 签字人用本自检已造的对应角色演示用户，用户名与 sys_user.role 严格匹配
        four_signers: tuple[tuple[str, str], ...] = (
            ("ENGINEER", "SELFTEST-E"),
            ("QUALITY", "SELFTEST-Q"),
            ("PURCHASE", "SELFTEST-P"),
            ("WORKSHOP", "SELFTEST-W"),
        )
        four_ret: list[dict[str, Any]] = []
        for sign_role, sign_user in four_signers:
            four_ret.append(
                server.signoff_submit(
                    safe_id, sign_role, sign_user, f"安全件{sign_role}齐签", "确认", conn=conn
                )
            )
        safe_after = int(
            conn.execute(
                text("SELECT COUNT(*) FROM signoff WHERE ecn_id = :e"),
                {"e": safe_id},
            ).scalar()
        )
        print(
            f"[调用 4/5] signoff_submit(安全件四方齐签) -> "
            f"codes={[r['code'] for r in four_ret]} rows {safe_before}->{safe_after}"
        )
        check(
            "安全件四方齐签四次全部成功、signoff 行数各增 1",
            all(r["code"] == 0 for r in four_ret) and safe_after - safe_before == 4,
            f"codes={[r['code'] for r in four_ret]} rows {safe_before}->{safe_after}",
        )
        # append-only 下按 id 倒序取每方最新一条有效会签，断言均为 approved
        latest_all_approved = True
        for sign_role, _sign_user in four_signers:
            latest_row = conn.execute(
                text(
                    "SELECT status FROM signoff WHERE ecn_id = :e AND role = :r "
                    "ORDER BY id DESC LIMIT 1"
                ),
                {"e": safe_id, "r": sign_role},
            ).first()
            if latest_row is None or str(latest_row[0]) != "approved":
                latest_all_approved = False
                break
        check(
            "安全件四方最新一条有效会签均为 approved",
            latest_all_approved,
            f"roles={[r for r, _ in four_signers]}",
        )

        before = int(
            conn.execute(
                text("SELECT COUNT(*) FROM signoff WHERE ecn_id = :e"),
                {"e": ord_id},
            ).scalar()
        )
        server.signoff_submit(
            ord_id, "QUALITY", "SELFTEST-Q", "第一次确认", "确认", conn=conn
        )
        server.signoff_submit(
            ord_id, "QUALITY", "SELFTEST-Q", "第二次确认", "确认", conn=conn
        )
        after = int(
            conn.execute(
                text("SELECT COUNT(*) FROM signoff WHERE ecn_id = :e"),
                {"e": ord_id},
            ).scalar()
        )
        check(
            "会签重复提交新增行而不是覆盖",
            after - before == 2,
            f"before={before} after={after}",
        )

        # ---- 工具 5：change_log_write（不推进 ECN 状态）----
        r9 = server.change_log_write(
            ord_id, "提交会签", "A", "B", "SELFTEST-E", conn=conn
        )
        print(f"[调用 5/5] change_log_write -> {brief(r9)}")
        check(
            "change_log_write 登记台账",
            r9["code"] == 0 and r9["data"]["action"] == "提交会签",
            f"id={r9['data'].get('id')}",
        )
        check(
            "action=提交会签 标记为编制时长基线事件",
            bool(r9["data"].get("baseline_event")),
        )
        status_now = str(
            conn.execute(
                text("SELECT status FROM ecn WHERE id = :e"), {"e": ord_id}
            ).scalar()
        )
        check(
            "change_log_write 不改动 ECN 状态",
            status_now == "draft",
            f"status={status_now}",
        )

    except Exception:
        FAIL += 1
        traceback.print_exc()
        print("[FAIL] 自检过程抛出异常")
    finally:
        # 所有业务写操作回滚：演示数据与工具写入均不落入业务库
        trans.rollback()
        conn.close()

    print(f"PASS {PASS} / FAIL {FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
