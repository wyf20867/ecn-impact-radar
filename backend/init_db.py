# -*- coding: utf-8 -*-
"""【禁用建表】本脚本不再创建任何表。

6 张业务表由 harness 目录 .workbuddy/specs/db_schema.sql 统一建立（业务库 ecn_radar）。
过去本脚本会调用 Base.metadata.create_all，在模型与 DDL 不完全一致时会建出
缺列 / 默认值不一致的表；为避免误跑破坏结构，现改为只打印提示并退出，
不执行任何建表 / 改表 / 清表操作。数据库结构变更一律走人工确认后的 SQL 脚本。
"""
from __future__ import annotations


def main() -> None:
    print("6 张表由 harness 目录 .workbuddy/specs/db_schema.sql 建，本脚本不建表。")
    print("未执行任何建表 / 改表 / 清表操作；结构变更须走人工确认后的 SQL 脚本。")


if __name__ == "__main__":
    main()
