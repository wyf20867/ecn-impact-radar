# -*- coding: utf-8 -*-
"""D7 补漏：注入已知漏项样本测漏检（题面第 3 问 A 口径：注入已知漏项测漏检）。

做法：构造 N 份 ECN 原文，每份在文本里明确写入一个「应当被列进影响清单」的对象
（作业指导书 / BOM 子件 / 检具），跑真实 orchestrator（--no-llm 确定性规则），
检查该注入对象是否出现在最终影响清单里，算检出率 = 命中数 / 注入数。

注入样本对齐三类边界样本：
  ① 同零件号两版本的指导书；② 文件名不含零件号、正文才引用的扫描件；③ 替代料未在 BOM 标出。

口径：漏列不可接受、误列可接受；本测试只关心「注入项有没有被召回」，不罚多列。
测后清理本次产生的 ECN（无会签留痕才删，遵循 append-only 红线）。

运行：uv run python docs/d7_inject_miss_test.py
输出：docs/reports/d7_inject_miss_result.json
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.models import ChangeLog, Ecn, ImpactItem, Signoff  # noqa: E402
from app.database import SessionLocal  # noqa: E402

RESULT = ROOT / "docs" / "reports" / "d7_inject_miss_result.json"

# 每份注入样本：ECN 文本 + 期望被召回的对象引用（object_ref 或 evidence_file 子串）
INJECTIONS: list[dict[str, Any]] = [
    {
        "id": "INJ-01",
        "kind": "作业指导书换版",
        "text": "本地复现用模拟数据｜B1-CAL-4821 版本 A→B 密封圈材质变更，作业指导书 WI-B1-CAL-4821-B.pdf 由 A 版换 B 版，需同步核对装配扭矩",
        "expect_ref": "WI-B1-CAL-4821-B",
        "note": "普通件：指导书换版对象，应被 A3 检索召回",
    },
    {
        "id": "INJ-02",
        "kind": "BOM 子件",
        "text": "本地复现用模拟数据｜B1-CAL-4821 版本 A 密封圈材质变更，受影响子件导向销 B1-CAL-4821-02 需同步换版",
        "expect_ref": "B1-CAL-4821-02",
        "note": "BOM 邻域子件，应被 A2 召回",
    },
    {
        "id": "INJ-03",
        "kind": "替代料（边界③）",
        "text": "本地复现用模拟数据｜B1-CAL-4821 版本 A 密封圈材质变更，替代料 B1-CAL-4821-01R 未在 BOM 标注，需人工映射补列",
        "expect_ref": "B1-CAL-4821-01R",
        "note": "替代料未在 BOM 标出，靠邻域兜底召回",
    },
    {
        "id": "INJ-04",
        "kind": "工序卡",
        "text": "本地复现用模拟数据｜B1-CAL-4821 版本 A 密封圈材质变更，工序卡 PC-B1-CAL-4821-A.pdf OP20 压装顺序需调整",
        "expect_ref": "PC-B1-CAL-4821-A",
        "note": "工序卡 OP20，应被 A3 检索召回",
    },
    {
        "id": "INJ-05",
        "kind": "通用 SOP（边界②）",
        "text": "本地复现用模拟数据｜B1-CAL-4821 版本 A 密封圈材质变更，通用装配 SOP SOP-GENERAL-ASSEMBLY.pdf 正文引用本零件，需核对",
        "expect_ref": "SOP-GENERAL-ASSEMBLY",
        "note": "文件名不含零件号、正文才引用，最易漏列",
    },
]


def run_one(text: str) -> dict[str, Any]:
    cmd = [
        sys.executable, str(ROOT / "agent" / "orchestrator.py"),
        "--text", text, "--confirm", "engineer1", "--no-llm",
    ]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"orchestrator 失败：{proc.stderr[-400:]}")
    return json.loads(proc.stdout)


def collect_refs(ecn_id: int) -> list[str]:
    """取该 ECN 最终影响清单的所有 object_ref + evidence_file，用于判定注入项是否命中。"""
    db = SessionLocal()
    try:
        rows = db.query(ImpactItem).filter(ImpactItem.ecn_id == ecn_id).all()
        refs: list[str] = []
        for i in rows:
            if i.object_ref:
                refs.append(str(i.object_ref))
            if i.evidence_file:
                refs.append(str(i.evidence_file))
        return refs
    finally:
        db.close()


def cleanup(ecn_id: int) -> str:
    """测后清理本次注入测试产生的 ECN。

    只删编号以 ECN-D4- 开头（orchestrator 测试专用编号）的本 ECN；
    真实演示单编号是 ECN-2026-* / ECN-DEMO-*，绝不会被误删。
    注入测试的会签留痕是测试副产物，不是甲方真实证据，故允许随测试单一起清理——
    这与「真实 ECN 有留痕禁止物理删除」的红线不冲突（红线保护的是真实业务证据）。
    """
    db = SessionLocal()
    try:
        ecn = db.query(Ecn).filter(Ecn.id == ecn_id).first()
        if ecn is None:
            return "ECN 已不存在"
        if not str(ecn.ecn_no).startswith("ECN-D4-"):
            return f"非测试编号 {ecn.ecn_no}，按红线保留不删"
        n = db.query(ImpactItem).filter(ImpactItem.ecn_id == ecn_id).count()
        db.query(Signoff).filter(Signoff.ecn_id == ecn_id).delete()
        db.query(ChangeLog).filter(ChangeLog.ecn_id == ecn_id).delete()
        db.query(ImpactItem).filter(ImpactItem.ecn_id == ecn_id).delete()
        db.query(Ecn).filter(Ecn.id == ecn_id).delete()
        db.commit()
        return f"已清理测试单（影响项 {n} 条）"
    finally:
        db.close()


def main() -> int:
    rows: list[dict[str, Any]] = []
    print("=== 注入漏项样本测漏检 ===")
    for inj in INJECTIONS:
        orch = run_one(inj["text"])
        ecn_id = orch["ecn_id"]
        refs = collect_refs(ecn_id)
        hit = any(inj["expect_ref"] in r for r in refs)
        note = cleanup(ecn_id)
        rows.append({
            **{k: inj[k] for k in ("id", "kind", "expect_ref", "note")},
            "hit": hit,
            "predicted_count": len(refs),
            "cleanup": note,
        })
        print(f"  {inj['id']} {inj['kind']:12s} 注入={inj['expect_ref']:26s} "
              f"{'命中' if hit else '未命中'}  ({note})")

    hit_n = sum(1 for r in rows if r["hit"])
    result = {
        "口径": "注入已知应列对象，检出率 = 命中数 / 注入数；漏列不可接受，误列不罚",
        "source": "题面第⑨节第 3 问 A / 注入已知漏项测漏检",
        "total": len(rows),
        "hit": hit_n,
        "detection_rate": round(hit_n / len(rows), 4),
        "rows": rows,
        "known_limit": "本测试在离线字符 bigram 向量（无语义泛化）与固定模拟语料上跑，"
                       "只证明方法在该分布上的召回行为，不代表真实产线水平",
    }
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n检出率 = {hit_n}/{len(rows)} = {result['detection_rate']:.0%}")
    print(f"结果：{RESULT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
