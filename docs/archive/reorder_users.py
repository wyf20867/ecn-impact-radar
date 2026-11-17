# -*- coding: utf-8 -*-
"""把演示账号 ID 重排为：管理员→工艺员→质量→采购→车间 = 1..5。sys_user.id 无外键依赖。"""
import pymysql

conn = pymysql.connect(
    host="127.0.0.1", user="root", password="root",
    database="ecn_radar", charset="utf8mb4", autocommit=True,
)
cur = conn.cursor()
# 先挪到 101..105 避免唯一键冲突
for new_id, username in enumerate(
    ["admin1", "engineer1", "quality1", "purchase1", "workshop1"], start=101
):
    cur.execute("UPDATE sys_user SET id=%s WHERE username=%s", (new_id, username))
# 再落回 1..5
for new_id, username in enumerate(
    ["admin1", "engineer1", "quality1", "purchase1", "workshop1"], start=1
):
    cur.execute("UPDATE sys_user SET id=%s WHERE username=%s", (new_id, username))
cur.execute("SELECT id,username,role FROM sys_user ORDER BY id")
for row in cur.fetchall():
    print(row)
conn.close()
