# -*- coding: utf-8 -*-
"""项目二·知识图谱专项自检（只读，不改任何业务表 / 文件）。

验证范围：
- 图谱从只读源正确构建（零件节点、装配边、文档实例、统计自洽）；
- 邻域零件与关联文档查询正确、确定性可复现；
- 图谱命中在 ``_doc_search`` 中仅作补位、带真实 chunk_id 可回链、依据口径不变；
- 只读性：构建与查询前后 BOM 快照文件字节不变、doc_index 行数不变、ECN/影响项等
  业务表行数不变（不新增表、不写状态机、不触发发布）。

结尾打印 PASS x / FAIL y，任一失败退出码非 0。
"""
from __future__ import annotations

import hashlib
import sys
from typing import Any

from sqlalchemy import text

try:
    from . import config, kg, server
except ImportError:  # uv run python mcp_server/selftest_kg.py
    import config
    import kg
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


def _file_md5(path: Any) -> str:
    """读文件字节算 MD5（只读打开），用于验证快照未被改写。"""
    return hashlib.md5(path.read_bytes()).hexdigest()


def _table_counts(conn: Any, tables: list[str]) -> dict[str, int]:
    """读取业务表行数快照（只读 SELECT），用于验证图谱不写业务数据。"""
    return {t: int(conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()) for t in tables}


def main() -> int:
    global PASS, FAIL
    tables = ["sys_user", "ecn", "impact_item", "signoff", "change_log", "doc_index"]
    snap_before = _file_md5(config.BOM_SNAPSHOT)

    from sqlalchemy import create_engine

    eng = create_engine(config.DB_URL)
    with eng.connect() as conn:
        counts_before = _table_counts(conn, tables)

        # ---- 1) 图谱构建 ----
        g = kg.build_graph()
        st = g["stats"]
        check("图谱构建含零件节点", st["part_nodes"] >= 19, f"part_nodes={st['part_nodes']}")
        check("图谱含装配边", st["edges"] >= 50, f"edges={st['edges']}")
        check("图谱含文档实例", st["doc_instances"] >= 40, f"doc_instances={st['doc_instances']}")
        check("装配图双向对称", all(
            b in g["assembly"].get(a, set()) for a, ns in g["assembly"].items() for b in ns
        ))

        # ---- 2) 邻域与关联文档查询 ----
        nb = kg.related_parts(g, "B1-CAL-4821", depth=1)
        check("邻域含父总成", "B1-ASM-9000" in nb, f"neighbors={nb[:6]}")
        check("邻域含子零件", "B1-CAL-4821-01" in nb)
        docs = kg.related_documents(g, "B1-CAL-4821")
        check("关联文档非空", len(docs) > 0, f"count={len(docs)}")
        check("关联文档依据非空", all(d["file_name"] and d["page"] for d in docs))
        check("查询确定性可复现", docs == kg.related_documents(g, "B1-CAL-4821"))
        types = {d["doc_type"] for d in docs}
        check("覆盖多类影响对象", {"WORK_INSTRUCTION", "PROCESS_CARD", "GAUGE_LIST"} <= types,
              f"types={sorted(types)}")

        # ---- 3) 文档检索图谱补位：命中不足时补入、且可回链 ----
        r = server.doc_search("总成装配", "B1-ASM-9000", 20, conn=conn)
        data = r["data"]
        kg_hits = [h for h in data["hits"] if h.get("source") == "kg"]
        check("doc_search 返回成功", r["code"] == 0)
        check("命中不足时图谱补位", data["kg_added"] > 0, f"kg_added={data['kg_added']}")
        check("kg_added 与实际一致", data["kg_added"] == len(kg_hits))
        check("图谱命中带真实 chunk_id 可回链", all(h["chunk_id"] for h in kg_hits))
        check("依据口径 file+page 非空", all(h["file_name"] and h["page"] for h in data["hits"]))
        check("图谱命中排位最后(score=0)", all(h["score"] == 0.0 for h in kg_hits))

        # 命中充足时不抢位：常规查询不应有图谱命中
        r2 = server.doc_search("密封圈扭矩 作业指导书", "B1-CAL-4821", 5, conn=conn)
        check("命中充足时图谱不抢位", r2["data"]["kg_added"] == 0,
              f"kg_added={r2['data']['kg_added']}")

        # ---- 4) 只读性：快照与业务表零改动 ----
        counts_after = _table_counts(conn, tables)
        check("BOM 快照字节未变", _file_md5(config.BOM_SNAPSHOT) == snap_before)
        check("6 张业务表行数未变", counts_after == counts_before, f"before={counts_before}")

    print(f"\nPASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
