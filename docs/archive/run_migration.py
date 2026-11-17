# -*- coding: utf-8 -*-
"""执行 migrate_demo_ids.sql 并校验结果（一次性脚本）。"""
from __future__ import annotations

from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parent
sql = (ROOT / "migrate_demo_ids.sql").read_text(encoding="utf-8")

conn = pymysql.connect(
    host="127.0.0.1", user="root", password="root",
    database="ecn_radar", charset="utf8mb4", autocommit=True,
)
cur = conn.cursor()
statements = [s.strip() for s in sql.split(";") if s.strip() and not s.strip().startswith("--")]
for stmt in statements:
    cur.execute(stmt)
print(f"SQL 已执行 {len(statements)} 条")

cur.execute("SELECT ecn_no, part_no FROM ecn ORDER BY id")
print("ECN 现状:", cur.fetchall())
cur.execute("SELECT COUNT(*) FROM impact_item WHERE object_ref LIKE '%%DEMO%%' OR evidence_file LIKE '%%DEMO%%'")
print("impact_item 残留 DEMO:", cur.fetchone()[0])
cur.execute("SELECT COUNT(*) FROM doc_index WHERE file_name LIKE '%%DEMO%%' OR part_no LIKE '%%DEMO%%'")
print("doc_index 残留 DEMO:", cur.fetchone()[0])
conn.close()
