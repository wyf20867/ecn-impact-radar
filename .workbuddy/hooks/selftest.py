# -*- coding: utf-8 -*-
"""PreToolUse 护栏自测：逐个把载荷喂给钩子，核对退出码。

载荷统一放在 selftest_cases.json，命令行保持干净。旧版把载荷内联在命令里，
既会被钩子自身误拦，又因为「命令含钩子文件名就整体放行」形成绕过通道；
这两处已在 D2 第二轮反馈循环里修掉，末两条用例就是它们的回归断言。

运行（cwd 不限）：uv run python .workbuddy/hooks/selftest.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE / "guard_ecn_redline.py"
CASES = HERE / "selftest_cases.json"


def main() -> int:
    """执行全部用例，返回 0 表示护栏行为符合预期。"""
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    failed = 0
    print("PreToolUse 护栏自测（2=拦截，0=放行）")
    print("-" * 64)
    for case in cases:
        proc = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(case["payload"], ensure_ascii=False),
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        actual = proc.returncode
        expect = int(case["expect"])
        ok = actual == expect
        if not ok:
            failed += 1
        flag = "PASS" if ok else "FAIL"
        print(f"[{flag}] {case['name']} :: expect={expect} actual={actual}")
        if not ok and proc.stderr.strip():
            print(f"       stderr: {proc.stderr.strip()[:160]}")
    print("-" * 64)
    print(f"护栏自测结果：PASS {len(cases) - failed} / FAIL {failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
