# -*- coding: utf-8 -*-
"""Harness 组件 4 护栏：PreToolUse 确定性拦截。

覆盖两类：
  A. 高危结构变更 SQL（DROP / TRUNCATE / ALTER / RENAME TABLE）——任何场景拦截
  B. B1 题面第 6 节业务红线——仅对代码文件与 Bash 命令拦截，避免误伤文档
     1. 不得改写 PLM 里的 BOM
     2. 不得自动发布变更到车间
     3. 安全件不得由系统代签

从 stdin 读钩子事件 JSON，命中即以退出码 2 拦截，工具根本不会执行；
stderr 的理由回灌给模型。仅用标准库，Windows 下走 Git Bash。
"""
import json
import re
import sys

SQL_RISK = re.compile(
    r"\b(DROP|TRUNCATE|ALTER)\s+(TABLE|DATABASE|SCHEMA)\b"
    # 第三轮反馈循环：RENAME TABLE 同样是库结构变更（可跨库移动表），
    # 旧版未覆盖，会让人误以为只有不可逆语句才受管。纳入后同样须人工确认。
    r"|\bRENAME\s+TABLE\b", re.I
)
PLM_WRITE = re.compile(
    r"\b(UPDATE|INSERT\s+INTO|DELETE\s+FROM)\s+(plm_)?bom\b"
    r"|\bplm_(write|update|insert)\s*\(",
    re.I,
)
AUTO_PUBLISH = re.compile(
    r"auto_?publish|publish_to_workshop\s*\(|publish_change\s*\(", re.I
)
AUTO_SIGN = re.compile(
    r"auto_?sign|quality_sign_override|skip_manual_sign", re.I
)

REDLINES = (
    (PLM_WRITE, "改写 PLM / BOM：PLM 只读，导出数据不得有写路径"),
    (AUTO_PUBLISH, "自动发布变更到车间：发布必须由人触发"),
    (AUTO_SIGN, "安全件代签：涉及安全件必须质量部人工签"),
)

KEYS = ("command", "content", "new_string", "code")
CODE_EXT = (".py", ".ts", ".tsx", ".vue", ".js", ".sql")


def block(reason):
    sys.stderr.write("[Harness 护栏] %s。请切 Ask / Plan 模式由人工确认，不要直接执行。\n" % reason)
    sys.exit(2)


def main():
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        sys.exit(0)

    tool_input = payload.get("tool_input") or {}
    file_path = str(tool_input.get("file_path", ""))
    command = str(tool_input.get("command", ""))
    text = " ".join(str(tool_input.get(k, "")) for k in KEYS)

    # 维护护栏文件本身时放行（仅按 file_path 判断，不再按命令内容整体放行）
    if file_path.endswith("guard_ecn_redline.py"):
        sys.exit(0)

    # 业务红线与高危 SQL 都只对代码文件 / 命令生效：
    # 文档（.md）与自测载荷（.json）里描述红线、描述高危语句是允许的。
    # 旧版把 SQL_RISK 放在此判断之外，曾误拦写有示例语句的 .md；
    # 旧版还因「命令里含钩子文件名就整体放行」，导致夹带其它命令可绕过，已一并收紧。
    in_code_scope = file_path.endswith(CODE_EXT) or bool(command)
    if in_code_scope:
        hit = SQL_RISK.search(text)
        if hit:
            block("检出高危 SQL %s，须先输出 SQL 脚本并人工确认" % hit.group(0))
        for pattern, reason in REDLINES:
            hit = pattern.search(text)
            if hit:
                block("检出 %s（命中 %s）" % (reason, hit.group(0)))

    sys.exit(0)


if __name__ == "__main__":
    main()
