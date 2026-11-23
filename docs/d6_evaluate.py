# -*- coding: utf-8 -*-
"""D6 评估：召回率（验收主指标）+ 编制时长 / 会签轮次（辅助指标）。

三部分（口径见 .workbuddy/specs/requirements.md 与 README.md）：
  A. RAG 检索召回率   —— 13 组「工艺员会写的 query → 期望(文件, 页码)」，经 MCP 协议
                         真实调 doc_search，算 recall@5（文件级）与页码精确率。
  B. 端到端清单召回率 —— 真实跑 agent/orchestrator.py（--no-llm 确定性规则），拿落库
                         影响项对比专家 ground truth（刻意含三个易漏列边界样本），
                         算 BOM 对象召回 + 依据文档召回；测后自动清理本脚本产生的数据。
  C. 编制时长 / 会签轮次 —— 取数口径 = D1 第 11 问 A：ecn.created_at → 首条
                         change_log(action=提交会签)；轮次 = 每个 ECN 的提交会签次数。

用法：
    uv run python docs/d6_evaluate.py                # 全部三部分
    uv run python docs/d6_evaluate.py --rag-only     # 只跑 A（不写库）
    uv run python docs/d6_evaluate.py --keep-data    # B 部分测后不清理（调试用）
    uv run python docs/d6_evaluate.py --export-set PATH  # 导出 GT_BOM_NODES/GT_DOCS/RAG_CASES 后退出
    uv run python docs/d6_evaluate.py --import-set PATH  # 从 JSON 覆盖上述常量后正常跑评估
    uv run python docs/d6_evaluate.py --compare-export PATH  # 空策略/全策略两轮评估对比 JSON 后退出

诚实口径：语料为内联固定模拟文本、向量是离线字符 bigram 哈希（无语义泛化）、
BOM 为只读 PLM 导出快照模拟。召回数字只代表「本复现环境」能力，不代表生产语义检索水平；
结果须连同限制一起写进 11-D6 文档，不得摘出来单讲。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.base import ChangeLog, Ecn, ImpactItem, make_db  # noqa: E402
from agent.mcp_client import build_connection, list_of, unwrap  # noqa: E402
from mcp_server import rag_strategies  # noqa: E402

# ---------------------------------------------------------------------------
# Ground truth（专家口径）：ECN 场景 =「B1-CAL-4821 密封圈材质变更，WI A→B 换版」
# ---------------------------------------------------------------------------

# BOM 对象：专家面对该 ECN 应列出的 BOM 节点
GT_BOM_NODES: list[dict[str, Any]] = [
    {"ref": "B1-CAL-4821-01", "boundary": False, "note": "密封圈（变更子件）"},
    {"ref": "B1-CAL-4821-01R", "boundary": True, "note": "替代料（边界③：快照未标注替代关系，易漏列）"},
    {"ref": "B1-CAL-4821-02", "boundary": False, "note": "导向销（受影响子件）"},
    {"ref": "B1-CAL-4821", "boundary": False, "note": "变更零件本体（A2 邻域刻意不含自身，预期漏列）"},
]

# 依据文档：专家应回链的 7 份文件
GT_DOCS: list[dict[str, Any]] = [
    {"file": "WI-B1-CAL-4821-B.pdf", "boundary": False, "note": "作业指导书 B 版（换版对象）"},
    {"file": "WI-B1-CAL-4821-A.pdf", "boundary": False, "note": "作业指导书 A 版（旧版，多列可接受）"},
    {"file": "SOP-GENERAL-ASSEMBLY.pdf", "boundary": True, "note": "边界②：文件名不含零件号，正文才引用，易漏列"},
    {"file": "PC-B1-CAL-4821-A.pdf", "boundary": False, "note": "工序卡 OP20 密封圈压装"},
    {"file": "GL-B1-CAL-4821-A.pdf", "boundary": False, "note": "专用检具清单（扭矩扳手 G-205 等）"},
    {"file": "GL-COMMON-GAUGE.pdf", "boundary": True, "note": "边界：通用检具多零件共用，易漏列"},
    {"file": "CN-B1-CAL-4821-A2B.pdf", "boundary": False, "note": "工艺更改说明 A→B"},
]

ECN_TEXT = (
    "本地复现用模拟数据｜B1-CAL-4821 版本 A 密封圈材质变更，作业指导书由 A 版换为 B 版，"
    "需同步核对工序卡 OP20 压装顺序与检具设定值"
)

# A 部分：query → 期望 (file_name, page)。query 用工艺员自然写法（部分贴近原文、部分口语化）。
RAG_CASES: list[dict[str, str]] = [
    {"q": "密封圈 压装 作业", "part": "B1-CAL-4821", "file": "WI-B1-CAL-4821-A.pdf", "page": "P12"},
    {"q": "导向销 拧紧扭矩 35", "part": "B1-CAL-4821", "file": "WI-B1-CAL-4821-A.pdf", "page": "P12-13"},
    {"q": "密封圈 压装顺序 扭矩上限", "part": "B1-CAL-4821", "file": "WI-B1-CAL-4821-B.pdf", "page": "P12"},
    {"q": "安全件 焊接 质量部 会签", "part": "B1-DSK-2350", "file": "WI-B1-DSK-2350-B.pdf", "page": "P8"},
    {"q": "制动钳体 装配 点检表", "part": "B1-CAL-4821", "file": "SOP-GENERAL-ASSEMBLY.pdf", "page": "P5"},
    {"q": "OP20 密封圈 压装 工序卡", "part": "B1-CAL-4821", "file": "PC-B1-CAL-4821-A.pdf", "page": "P3"},
    {"q": "总成 气密测试", "part": "B1-CAL-4821", "file": "PC-B1-CAL-4821-A.pdf", "page": "P4"},
    {"q": "扭矩扳手 气密检具 校准", "part": "B1-CAL-4821", "file": "GL-B1-CAL-4821-A.pdf", "page": "P1"},
    {"q": "检具 换版 扭矩扳手 设定值", "part": "B1-CAL-4821", "file": "GL-B1-CAL-4821-A.pdf", "page": "P2"},
    {"q": "通规 尺寸抽检", "part": "B1-CAL-4821", "file": "GL-COMMON-GAUGE.pdf", "page": "P6"},
    {"q": "密封圈 材质 换版 更改说明", "part": "B1-CAL-4821", "file": "CN-B1-CAL-4821-A2B.pdf", "page": "P1"},
    {"q": "替代料 补列 人工映射", "part": "B1-CAL-4821", "file": "CN-B1-CAL-4821-A2B.pdf", "page": "P2"},
    {"q": "卡钳装饰罩 卡扣 压合", "part": "B1-CAP-4821", "file": "WI-B1-CAP-4821-A.pdf", "page": "P7"},
]

RESULT_PATH = ROOT / "docs" / "reports" / "d6_eval_result.json"


# ---------------------------------------------------------------------------
# 评估集导入 / 导出（默认无参数时常量与指标口径完全不变）
# ---------------------------------------------------------------------------
def export_set(path: Path) -> None:
    """把三份 ground truth 常量写成 JSON，便于离线维护 / A/B 复用。"""
    payload: dict[str, Any] = {
        "GT_BOM_NODES": GT_BOM_NODES,
        "GT_DOCS": GT_DOCS,
        "RAG_CASES": RAG_CASES,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"评估集已导出到 {path}")


def import_set(path: Path) -> None:
    """从 JSON 覆盖三份 ground truth 常量；缺字段 / 非列表直接报错，不静默降级。"""
    global GT_BOM_NODES, GT_DOCS, RAG_CASES
    payload = json.loads(path.read_text(encoding="utf-8"))
    keys = ("GT_BOM_NODES", "GT_DOCS", "RAG_CASES")
    for key in keys:
        if not isinstance(payload.get(key), list):
            raise ValueError(f"评估集缺少列表字段 {key}")
    GT_BOM_NODES = payload["GT_BOM_NODES"]
    GT_DOCS = payload["GT_DOCS"]
    RAG_CASES = payload["RAG_CASES"]
    print(
        f"评估集已导入 {path}：BOM {len(GT_BOM_NODES)} / 文档 {len(GT_DOCS)} / query {len(RAG_CASES)}"
    )


def compare_export(path: Path) -> None:
    """跑「空策略 / 全策略」两轮评估并导出对比 JSON。

    两轮都复用现有 A/B 评估函数与指标口径（recall@5、页码精确率、BOM/文档召回、
    边界命中），不做任何新口径计算；try/finally 保证开关恢复到调用前状态，不污染
    后续评估。开关经运行期状态文件同步 MCP 子进程，因此两轮都走真实检索。
    """
    all_ids = [str(s["id"]) for s in rag_strategies.STRATEGIES]
    original = rag_strategies.get_enabled()
    rounds: list[dict[str, Any]] = []
    try:
        for name, ids in (("baseline", []), ("all", all_ids)):
            rag_strategies.set_enabled(ids)
            active = rag_strategies.get_enabled()
            print(f"\n== 对比轮次 {name}（enabled={active}）==")
            rag = asyncio.run(eval_rag())
            e2e = eval_endtoend(keep_data=False)
            rounds.append(
                {
                    "name": name,
                    "enabled": active,
                    "metrics": {
                        "recall_at_5": rag["recall_at_5"],
                        "page_exact_rate": rag["page_exact_rate"],
                        "hit_count": rag["hit_count"],
                        "page_ok_count": rag["page_ok_count"],
                        "total": rag["total"],
                        "bom_recall": e2e["bom_recall"],
                        "doc_recall": e2e["doc_recall"],
                        "bom_hit": e2e["bom_hit"],
                        "doc_hit": e2e["doc_hit"],
                        "boundary_recall": e2e["boundary_recall"],
                    },
                    "rag": rag,
                    "end_to_end": e2e,
                }
            )
            print(
                f'  recall@5={rag["recall_at_5"]:.0%}（{rag["hit_count"]}/{rag["total"]}）；'
                f'页码精确={rag["page_exact_rate"]:.0%}；'
                f'BOM={e2e["bom_recall"]:.0%}；文档={e2e["doc_recall"]:.0%}；'
                f'边界={e2e["boundary_recall"]}'
            )
    finally:
        rag_strategies.set_enabled(original)

    payload: dict[str, Any] = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "note": (
            "两轮均复用 D6 现有 A/B 评估口径；baseline=空策略（与改造前逐字节一致），"
            "all=四层策略全开；开关在 try/finally 中恢复，不改变默认行为。"
        ),
        "strategy_layers": rag_strategies.describe_layers(),
        "rounds": rounds,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n策略对比 JSON 已导出到 {path}（开关已恢复为 {original}）")


# ---------------------------------------------------------------------------
# A. RAG 检索召回率
# ---------------------------------------------------------------------------
async def eval_rag() -> dict[str, Any]:
    """经 MCP 协议调 doc_search，逐 case 判断期望文件是否进 top5、页码是否精确。"""
    from langchain_mcp_adapters.client import MultiServerMCPClient
    from langchain_mcp_adapters.tools import load_mcp_tools

    rows: list[dict[str, Any]] = []
    client = MultiServerMCPClient(build_connection())
    async with client.session("ecn_radar") as session:
        tools_list = await load_mcp_tools(session)
        tools = {tool.name: tool for tool in tools_list}
        doc_search = tools["doc_search"]
        for case in RAG_CASES:
            res = unwrap(
                await doc_search.ainvoke(
                    {"query": case["q"], "part_no": case["part"], "top_k": 5}
                )
            )
            hits = list_of(res, "hits")
            files_in_top5 = [str(h.get("file_name") or "") for h in hits]
            hit_row = next(
                (h for h in hits if str(h.get("file_name")) == case["file"]), None
            )
            page_exact = bool(hit_row) and str(hit_row.get("page")) == case["page"]
            rows.append(
                {
                    "query": case["q"],
                    "expected": f'{case["file"]} #{case["page"]}',
                    "hit": hit_row is not None,
                    "page_exact": page_exact,
                    "hit_page": str(hit_row.get("page")) if hit_row else "",
                    "hit_rank": files_in_top5.index(case["file"]) + 1 if hit_row else 0,
                    "top5_files": files_in_top5,
                }
            )
    hit_count = sum(1 for r in rows if r["hit"])
    page_ok = sum(1 for r in rows if r["page_exact"])
    return {
        "cases": rows,
        "total": len(rows),
        "recall_at_5": round(hit_count / len(rows), 4),
        "page_exact_rate": round(page_ok / len(rows), 4),
        "hit_count": hit_count,
        "page_ok_count": page_ok,
    }


# ---------------------------------------------------------------------------
# B. 端到端清单召回率（真实 orchestrator，测后清理）
# ---------------------------------------------------------------------------
def run_orchestrator() -> dict[str, Any]:
    """子进程跑一遍 A1→A5（--no-llm 确定性规则），返回编排器结构化输出。"""
    cmd = [
        sys.executable,
        str(ROOT / "agent" / "orchestrator.py"),
        "--text",
        ECN_TEXT,
        "--confirm",
        "engineer1",
        "--no-llm",
    ]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"orchestrator 失败（exit={proc.returncode}）：{proc.stderr[-500:]}")
    return json.loads(proc.stdout)


def eval_endtoend(keep_data: bool) -> dict[str, Any]:
    """拿落库影响项对比 ground truth，算两个召回率；默认测后清理。"""
    orch = run_orchestrator()
    ecn_id = orch["ecn_id"]
    db = make_db()
    try:
        ecn = db.query(Ecn).filter(Ecn.id == ecn_id).first()
        items = db.query(ImpactItem).filter(ImpactItem.ecn_id == ecn_id).all()
        pred_bom = sorted(
            {i.object_ref for i in items if i.object_type == "BOM_NODE"}
        )
        pred_docs = sorted({str(i.evidence_file or "") for i in items if i.evidence_file})

        bom_rows = [
            {
                **gt,
                "hit": any(p == gt["ref"] or p.startswith(gt["ref"]) for p in pred_bom),
            }
            for gt in GT_BOM_NODES
        ]
        doc_rows = [
            {**gt, "hit": gt["file"] in pred_docs} for gt in GT_DOCS
        ]
        bom_hit = sum(1 for r in bom_rows if r["hit"])
        doc_hit = sum(1 for r in doc_rows if r["hit"])
        boundary_hit = sum(
            1 for r in bom_rows + doc_rows if r["boundary"] and r["hit"]
        )
        boundary_total = sum(1 for r in bom_rows + doc_rows if r["boundary"])

        # 编制时长（D1 第 11 问 A 口径）：created_at → 首条「提交会签」
        baseline = (
            db.query(ChangeLog)
            .filter(ChangeLog.ecn_id == ecn_id, ChangeLog.action == "提交会签")
            .order_by(ChangeLog.id.asc())
            .first()
        )
        compile_seconds = None
        if baseline is not None and ecn is not None:
            compile_seconds = round(
                (baseline.created_at - ecn.created_at).total_seconds(), 1
            )

        result = {
            "ecn_no": orch["ecn_no"],
            "ecn_id": ecn_id,
            "final_status": orch["final_status"],
            "llm_mode": orch["llm_mode"],
            "predicted_total": len(items),
            "pred_bom_nodes": pred_bom,
            "pred_evidence_docs": pred_docs,
            "bom_recall": round(bom_hit / len(GT_BOM_NODES), 4),
            "doc_recall": round(doc_hit / len(GT_DOCS), 4),
            "bom_hit": bom_hit,
            "doc_hit": doc_hit,
            "boundary_recall": f"{boundary_hit}/{boundary_total}",
            "compile_seconds": compile_seconds,
            "bom_detail": bom_rows,
            "doc_detail": doc_rows,
        }

        if not keep_data:
            # 清理本脚本产生的评估数据：仅删本 ECN 的子行 + 主行。
            # 安全护栏：若已有会签留痕（不该发生，本评估停在 pending）则拒绝删除、留待人工。
            from agent.base import Signoff

            signoff_rows = db.query(Signoff).filter(Signoff.ecn_id == ecn_id).count()
            if signoff_rows:
                result["cleaned"] = False
                result["cleaned_note"] = f"该 ECN 已有 {signoff_rows} 条会签留痕，按 append-only 口径不删除，请人工处理"
            else:
                item_rows = db.query(ImpactItem).filter(ImpactItem.ecn_id == ecn_id).count()
                db.query(ImpactItem).filter(ImpactItem.ecn_id == ecn_id).delete()
                db.query(ChangeLog).filter(ChangeLog.ecn_id == ecn_id).delete()
                db.query(Ecn).filter(Ecn.id == ecn_id).delete()
                db.commit()
                result["cleaned"] = True
                result["cleaned_note"] = f"已删除评估 ECN {orch['ecn_no']} 及其影响项/台账（影响项 {item_rows} 条）"
        else:
            result["cleaned"] = False
        return result
    finally:
        db.close()


# ---------------------------------------------------------------------------
# C. 会签轮次（全库口径）
# ---------------------------------------------------------------------------
def eval_rounds() -> dict[str, Any]:
    """轮次 = 每个 ECN 的 change_log(action=提交会签) 次数：1 次=一轮，驳回重提则 +1。"""
    db = make_db()
    try:
        rows = (
            db.query(Ecn.ecn_no, ChangeLog.ecn_id)
            .join(ChangeLog, ChangeLog.ecn_id == Ecn.id)
            .filter(ChangeLog.action == "提交会签")
            .all()
        )
        per_ecn: dict[str, int] = {}
        for ecn_no, _ecn_id in rows:
            per_ecn[ecn_no] = per_ecn.get(ecn_no, 0) + 1
        dist: dict[str, int] = {}
        for n in per_ecn.values():
            key = f"{n}轮"
            dist[key] = dist.get(key, 0) + 1
        return {
            "definition": "轮次 = change_log 中 action=提交会签 的次数（驳回重提会再 +1）",
            "per_ecn": per_ecn,
            "distribution": dist,
            "ecn_count": len(per_ecn),
        }
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="D6 召回率与辅助指标评估")
    parser.add_argument("--rag-only", action="store_true", help="只跑 A 部分（不写库）")
    parser.add_argument("--keep-data", action="store_true", help="B 部分测后不清理评估数据")
    parser.add_argument("--export-set", type=Path, default=None, help="导出评估集 JSON 后退出")
    parser.add_argument("--import-set", type=Path, default=None, help="从 JSON 覆盖评估集后正常跑评估")
    parser.add_argument(
        "--compare-export", type=Path, default=None,
        help="空策略/全策略两轮评估后导出对比 JSON 并退出（默认无参数行为不变）",
    )
    args = parser.parse_args()

    # 导入导出优先于评估流程；无参数时三份常量保持原样，结果与报告路径不变。
    if args.export_set is not None:
        export_set(args.export_set)
        return 0
    if args.import_set is not None:
        try:
            import_set(args.import_set)
        except (OSError, ValueError) as exc:
            print(f"评估集导入失败：{exc}", file=sys.stderr)
            return 1
    if args.compare_export is not None:
        try:
            compare_export(args.compare_export)
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"策略对比导出失败：{exc}", file=sys.stderr)
            return 1
        return 0

    report: dict[str, Any] = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S")}

    print("== A. RAG 检索召回率（MCP doc_search，recall@5）==")
    rag = asyncio.run(eval_rag())
    report["rag"] = rag
    for r in rag["cases"]:
        mark = "HIT " if r["hit"] else "MISS"
        page = f'页码精确({r["hit_page"]})' if r["page_exact"] else (f'命中但页码 {r["hit_page"] or "—"}' if r["hit"] else "未命中")
        print(f'  [{mark}] {r["query"]} → 期望 {r["expected"]} ｜ {page} ｜ rank={r["hit_rank"] or "-"}')
    print(
        f'  ⇒ recall@5 = {rag["hit_count"]}/{rag["total"]} = {rag["recall_at_5"]:.0%}，'
        f'页码精确率 = {rag["page_ok_count"]}/{rag["total"]} = {rag["page_exact_rate"]:.0%}'
    )

    if not args.rag_only:
        print("\n== B. 端到端清单召回率（真实 orchestrator --no-llm）==")
        e2e = eval_endtoend(keep_data=args.keep_data)
        report["end_to_end"] = e2e
        print(f'  评估 ECN：{e2e["ecn_no"]}（id={e2e["ecn_id"]}，终态 {e2e["final_status"]}，llm_mode={e2e["llm_mode"]}）')
        print(f'  预测影响项 {e2e["predicted_total"]} 条；BOM 对象 {len(e2e["pred_bom_nodes"])} 个；依据文档 {len(e2e["pred_evidence_docs"])} 份')
        for r in e2e["bom_detail"]:
            mark = "HIT " if r["hit"] else "MISS"
            tag = "（边界）" if r["boundary"] else ""
            print(f'  [{mark}] BOM {r["ref"]}{tag} {r["note"]}')
        for r in e2e["doc_detail"]:
            mark = "HIT " if r["hit"] else "MISS"
            tag = "（边界）" if r["boundary"] else ""
            print(f'  [{mark}] 依据 {r["file"]}{tag} {r["note"]}')
        print(
            f'  ⇒ BOM 对象召回 = {e2e["bom_hit"]}/{len(GT_BOM_NODES)} = {e2e["bom_recall"]:.0%}；'
            f'依据文档召回 = {e2e["doc_hit"]}/{len(GT_DOCS)} = {e2e["doc_recall"]:.0%}；'
            f'边界样本命中 {e2e["boundary_recall"]}'
        )
        if e2e.get("compile_seconds") is not None:
            print(f'  ⇒ 编制时长（created_at→提交会签）= {e2e["compile_seconds"]}s（系统辅助实测）')
        if e2e.get("cleaned_note"):
            print(f'  ⇒ {e2e["cleaned_note"]}')

        print("\n== C. 会签轮次（全库）==")
        rounds = eval_rounds()
        report["rounds"] = rounds
        print(f'  口径：{rounds["definition"]}')
        for ecn_no, n in sorted(rounds["per_ecn"].items()):
            print(f'  {ecn_no}: {n} 轮')
        print(f'  分布：{rounds["distribution"]}（共 {rounds["ecn_count"]} 份 ECN 有提交记录）')

    RESULT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n结果已写入 {RESULT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
