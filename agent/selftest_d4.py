# -*- coding: utf-8 -*-
"""D4 端到端实测：真实 MySQL + 真实 MCP session + 真实本地 Qwen。

不依赖 uvicorn、不启动任何常驻服务、不执行任何表结构变更、不删表清表删数据；
演示数据用带时间戳的唯一 ecn_no，全部标注「本地复现用模拟数据」，重复运行幂等。

覆盖 10 项断言：
  1 未确认闸门 / 2 正常闭环 / 3 默认不发布 / 4 漏列拦截 / 5 无依据拦截 /
  6 安全件必要条件（缺质量本人签 1008 / 管理员代签被拒）+ 四方齐签走通 logged /
  7 会签 append-only（含驳回回流）/ 8 依据可回链 /
  9 模型回退 + 真实模型路径可证明（9c 先探测 Ollama，在线须至少一个智能体 llm）/
  10 至少 1 个 RAG 工具与 1 个业务库工具被真实调用。

运行：uv run python agent/selftest_d4.py [--no-llm] [--llm-timeout 90]
结尾打印 PASS x / FAIL y，任一失败退出码非 0。
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import os
import sys
from datetime import datetime
from typing import Any

# 在 import 业务模块前固定：selftest 不写运行记录样例文件（避免反复运行撑大文件）
os.environ["ECN_RUNLOG_ENABLED"] = "0"
# 不再把 ECN_LLM_TIMEOUT 钉成 8 秒：默认沿用 llm.py 的 90 秒（或外部环境变量覆盖），
# 让 9c 的真实模型路径有机会真正返回；9b 与离线分支再各自用短超时快速回退。

from base import (  # noqa: E402
    AgentResult,
    BizError,
    ChangeLog,
    Code,
    Ecn,
    ImpactItem,
    ItemStatus,
    RunContext,
    Signoff,
    SignoffStatus,
    SysUser,
    assert_quality_sign_for_logged,
    assert_submit_rules,
    latest_effective_signoff,
    make_db,
)
from mcp_client import unwrap  # noqa: E402
from orchestrator import open_tools, run_pipeline  # noqa: E402
import a4_list_merger  # noqa: E402
import a5_signoff_ledger  # noqa: E402
import llm  # noqa: E402

TS: str = datetime.now().strftime("%Y%m%d%H%M%S")
_SEQ = itertools.count(1)
_CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    """记录并即时打印一项断言。"""
    _CHECKS.append((name, bool(ok), detail))
    print(("[PASS] " if ok else "[FAIL] ") + name + (" :: " + detail if detail else ""))


def mk_text(tag: str) -> str:
    """造带唯一 ecn_no、标注模拟数据的 ECN 原文。"""
    return (
        f"本地复现用模拟数据｜ECN-D4-{TS}-{tag}-{next(_SEQ)}："
        "B1-CAL-4821 版本 A 密封圈装配扭矩由 25N·m 调整为 30N·m，需同步修订作业指导书"
    )


def new_ecn(db: Any, status: str, safety_flag: int, tag: str) -> Ecn:
    """边界测试用：手动建一个 draft/pending 的模拟 ECN（不删不改任何既有数据）。"""
    ecn = Ecn(
        ecn_no=f"ECN-D4-{TS}-{tag}-{next(_SEQ)}",
        title="本地复现用模拟数据｜selftest 边界 ECN",
        part_no="B1-CAL-4821",
        part_version="A",
        summary="本地复现用模拟数据（与甲方真实数据无关）",
        safety_flag=safety_flag,
        status=status,
        created_by="local-selftest",
    )
    db.add(ecn)
    db.commit()
    return ecn


def _ollama_online() -> bool:
    """轻量探测 Ollama 是否在线：GET /api/tags，2 秒不通即视为离线。

    9c 用它区分「模型服务确实可用」与「服务不可用」，避免把兜底绿灯当成模型通；
    trust_env=False 强制直连，绕开环境里可能存在的 HTTP 代理，探测结果才可靠。
    """
    try:
        import httpx

        with httpx.Client(trust_env=False, timeout=2.0) as client:
            resp = client.get(
                llm.ECN_OLLAMA_BASE_URL.rstrip("/") + "/api/tags"
            )
        return resp.status_code == 200
    except Exception:
        return False


async def main(no_llm: bool, llm_timeout: float | None) -> int:
    """跑全部场景；返回进程退出码。"""
    # --llm-timeout 显式给出才覆盖；否则沿用 llm.py 的默认 90 / ECN_LLM_TIMEOUT，
    # 让 9c 的真实模型路径有足够预算返回。9b 与离线分支再局部用短超时快速回退。
    if llm_timeout is not None:
        llm.LLM_TIMEOUT = llm_timeout

    # ===================== 主链路（每次开一次独立 MCP session） =====================
    # 1 未确认闸门：不传 confirmed_by，必须停在 draft
    s1 = await run_pipeline(mk_text("gate"), use_llm=False)
    check(
        "1 未确认闸门停在 draft、无 signoff、无 change_log 基线事件",
        s1["gated"]
        and s1["final_status"] == "draft"
        and s1["signoff_count"] == 0
        and s1["change_log_count"] == 0
        and len(s1["pending_confirm"]) > 0,
        f"status={s1['final_status']} signoff={s1['signoff_count']} log={s1['change_log_count']}",
    )
    check(
        "1b 待确认清单每条含对象 / 依据文件+页码 / 来源",
        bool(s1["pending_confirm"])
        and all(
            {"object", "evidence_file", "evidence_page", "source"} <= set(x)
            and str(x["evidence_file"]).strip()
            and str(x["evidence_page"]).strip()
            for x in s1["pending_confirm"]
        ),
    )

    # 2 正常闭环：确认 → pending → 四方齐签 → signed → 台账 → logged → 显式发布 → published
    s2 = await run_pipeline(
        mk_text("full"),
        confirmed_by="engineer1",
        publish=True,
        published_by="workshop1",
        use_llm=False,
    )
    check(
        "2 正常闭环走到 published（四方齐签 + 台账）",
        s2["ok"]
        and s2["final_status"] == "published"
        and s2["signoff_count"] >= 4
        and s2["change_log_count"] >= 2
        and s2["impact_item_count"] > 0,
        f"status={s2['final_status']} signoff={s2['signoff_count']} log={s2['change_log_count']}",
    )
    check(
        "2b A5 四方全部真实 approved 会签",
        len(s2["agents"]["A5"]["payload"].get("signoff_results", [])) == 4,
    )

    # 3 默认不发布：不传 publish，停在 logged
    s3 = await run_pipeline(
        mk_text("nopub"), confirmed_by="engineer1", use_llm=False
    )
    check(
        "3 默认不发布停在 logged",
        s3["final_status"] == "logged"
        and not s3["agents"]["A5"]["payload"].get("published"),
        f"status={s3['final_status']}",
    )

    # 6c 安全件四方齐签可走通：工具层不再排他拒绝非质量角色；publish 缺省 False 停在 logged
    s6c = await run_pipeline(
        mk_text("safety"), confirmed_by="engineer1", safety_flag=1, use_llm=False
    )
    a5_payload = s6c["agents"].get("A5", {}).get("payload", {})
    # 因角色被拒的拦截项带 "role" 键（齐签未全 / 发布人校验走的是其它键）
    role_rejected = [
        x for x in a5_payload.get("intercepted", []) if "role" in x
    ]
    check(
        "6c 安全件四方齐签可走通（publish=False 停在 logged）",
        s6c["final_status"] == "logged"
        and a5_payload.get("signoff_count", 0) >= 4
        and len(role_rejected) == 0,
        f"status={s6c['final_status']} signoff={a5_payload.get('signoff_count')} "
        f"role_rejected={len(role_rejected)}",
    )

    # 9 模型回退 + 真实模型路径可证明
    # 9a 强制规则（use_llm=False）链路跑完且 llm_mode=rule_fallback
    check(
        "9a 强制规则（use_llm=False）链路跑完且 llm_mode=rule_fallback",
        s1["ok"] and s1["llm_mode"] == "rule_fallback",
        f"llm_mode={s1['llm_mode']}",
    )

    # 9b 模拟「模型服务不可用」：临时把地址指向明显不可达端口 + 短超时，让三次
    #     模型调用真实发起后快速失败并回退，避免整条 selftest 等 90 秒 × 3。
    saved_url = llm.ECN_OLLAMA_BASE_URL
    saved_timeout = llm.LLM_TIMEOUT
    try:
        llm.ECN_OLLAMA_BASE_URL = "http://127.0.0.1:1"
        llm.LLM_TIMEOUT = 3.0
        s9b = await run_pipeline(
            mk_text("nollm-env"), confirmed_by="engineer1", use_llm=True
        )
    finally:
        llm.ECN_OLLAMA_BASE_URL = saved_url
        llm.LLM_TIMEOUT = saved_timeout
    check(
        "9b 模型服务不可用时链路仍跑完、llm_mode=rule_fallback（不可达地址+短超时）",
        s9b["ok"] and s9b["llm_mode"] == "rule_fallback",
        f"status={s9b['final_status']} llm_mode={s9b['llm_mode']}",
    )

    # 9c 真实本地模型路径可证明：先轻量探测 Ollama 是否在线；在线则给足超时，
    #     断言至少一个智能体 llm_mode=llm（确实调用了模型，而非兜底绿灯）；
    #     离线才允许 rule_fallback（短超时快速回退，链路仍跑完）。
    if not no_llm:
        ollama_up = _ollama_online()
        saved_timeout = llm.LLM_TIMEOUT
        # 在线：用不小于 90 秒的预算让短 prompt 真正返回；离线：3 秒快速回退
        llm.LLM_TIMEOUT = max(saved_timeout, 90.0) if ollama_up else 3.0
        try:
            s9c = await run_pipeline(
                mk_text("qwen"), confirmed_by="engineer1", use_llm=True
            )
        finally:
            llm.LLM_TIMEOUT = saved_timeout
        agent_modes = {
            r["llm_mode"]
            for r in s9c["agents"].values()
            if r["llm_mode"] != "not_used"
        }
        ok9c = s9c["ok"] and (
            "llm" in agent_modes
            if ollama_up
            else s9c["llm_mode"] == "rule_fallback"
        )
        check(
            "9c 真实本地模型路径可证明（Ollama 在线须至少一个智能体 llm_mode=llm，离线才允许 rule_fallback）",
            ok9c,
            f"ollama_online={ollama_up} agent_modes={sorted(agent_modes)} "
            f"llm_mode={s9c['llm_mode']}",
        )

    # 10 工具覆盖：运行记录里可数出至少 1 个 RAG + 1 个业务库工具
    inv: dict[str, int] = s2["tool_inventory"]
    biz_tools = {
        "bom_neighborhood_query",
        "impact_item_write",
        "signoff_submit",
        "change_log_write",
    }
    check(
        "10 运行记录里至少 1 个 RAG 工具与 1 个业务库工具被真实调用",
        inv.get("doc_search", 0) >= 1
        and any(inv.get(k, 0) >= 1 for k in biz_tools),
        f"tool_inventory={inv}",
    )

    # ============ 边界测试：复用一次 MCP session + 一个只读/写会话 ============
    async with open_tools() as tools:
        db = make_db()
        try:
            ctx = RunContext(
                tools=tools,
                db=db,
                runlog=None,  # 边界测试不写运行记录文件
                confirmed_by="engineer1",
                use_llm=False,
            )

            # 2c 阶段留痕：change_log 含「提交会签」基线事件与「登记台账」
            logs2 = db.query(ChangeLog).filter(
                ChangeLog.ecn_id == s2["ecn_id"]
            ).all()
            actions = {str(x.action) for x in logs2}
            check(
                "2c 台账含提交会签基线事件与登记台账（pending→signed→logged 阶段留痕）",
                "提交会签" in actions and "登记台账" in actions,
                f"actions={sorted(actions)}",
            )

            # 8 依据可回链：最终每条 confirmed 影响项 evidence_file + evidence_page 非空
            confirmed = (
                db.query(ImpactItem)
                .filter(
                    ImpactItem.ecn_id == s2["ecn_id"],
                    ImpactItem.status == ItemStatus.CONFIRMED.value,
                )
                .all()
            )
            check(
                "8 每条 confirmed 影响项 evidence_file 与 evidence_page 均非空",
                len(confirmed) > 0
                and all(
                    str(i.evidence_file or "").strip()
                    and str(i.evidence_page or "").strip()
                    for i in confirmed
                ),
                f"confirmed_items={len(confirmed)}",
            )

            # 4 漏列拦截：人为去掉 WORK_INSTRUCTION，提交被拒且状态不推进
            e4 = new_ecn(db, "draft", 0, "miss")
            ctx.ecn_id = int(e4.id)
            fake_a3 = AgentResult(
                agent_id="A3",
                ok=True,
                payload={
                    "candidates": [
                        {
                            "object_type": "BOM_NODE",
                            "object_ref": f"SELFTEST-BOM-ONLY-{next(_SEQ)}",
                            "evidence_file": "WI-B1-CAL-4821-A.pdf",
                            "evidence_page": "12",
                            "evidence_bom_row": "",
                            "source": "agent",
                            "reason": "漏列拦截测试",
                        }
                    ],
                    "manual_supplement": [],
                },
            )
            r4 = await a4_list_merger.run(ctx, fake_a3)
            e4_now = db.query(Ecn).filter(Ecn.id == e4.id).first()
            check(
                "4 去掉 WORK_INSTRUCTION 后提交被拒（assert_submit_rules）、状态不推进",
                (not r4.ok)
                and r4.payload.get("blocked") is True
                and r4.payload.get("code") == Code.INVALID_PARAM
                and str(e4_now.status) == "draft",
                f"code={r4.payload.get('code')} status={e4_now.status}",
            )

            # 4b 规则级再断言一次：缺必列类型的列表调用 assert_submit_rules 必抛错
            try:
                assert_submit_rules(
                    [
                        ImpactItem(
                            object_type="BOM_NODE",
                            object_ref="rule-level-only-bom",
                            evidence_file="f.pdf",
                            evidence_page="P1",
                        )
                    ]
                )
                rule_blocked = False
            except BizError:
                rule_blocked = True
            check("4b assert_submit_rules 规则级拒绝漏列", rule_blocked)

            # 5 无依据拦截：impact_item_write 整批拒绝、零行落库
            before = db.query(ImpactItem).filter(
                ImpactItem.ecn_id == e4.id
            ).count()
            res5 = unwrap(
                await tools["impact_item_write"].ainvoke(
                    {
                        "ecn_id": int(e4.id),
                        "items": [
                            {
                                "object_type": "PROCESS_CARD",
                                "object_ref": f"SELFTEST-NO-EV-{next(_SEQ)}",
                                "evidence_file": "f.pdf",
                                "evidence_page": "",  # 缺页码：不构成有效依据
                            }
                        ],
                    }
                )
            )
            after = db.query(ImpactItem).filter(ImpactItem.ecn_id == e4.id).count()
            data5 = res5.get("data") if isinstance(res5.get("data"), dict) else {}
            check(
                "5 缺依据批次被 impact_item_write 整批拒绝、零行落库",
                res5.get("code") == Code.MISSING_EVIDENCE
                and data5.get("batch_rejected") is True
                and before == after,
                f"code={res5.get('code')} rows {before}->{after}",
            )

            # 6a 安全件缺质量本人签：assert_quality_sign_for_logged 抛 1008
            e6 = new_ecn(db, "pending", 1, "safety-gate")
            quality_code: int | None = None
            try:
                assert_quality_sign_for_logged(db, e6)
            except BizError as exc:
                quality_code = exc.code
            check(
                "6a 安全件缺质量本人签禁止进 logged（1008）",
                quality_code == Code.MISSING_QUALITY_SIGN,
                f"code={quality_code}",
            )

            # 6b 管理员代签被拒
            res6b = unwrap(
                await tools["signoff_submit"].ainvoke(
                    {
                        "ecn_id": int(e6.id),
                        "role": "QUALITY",
                        "approver": "admin1",
                        "opinion": "本地复现用模拟数据｜管理员代签测试",
                        "action": "确认",
                    }
                )
            )
            check(
                "6b 管理员代签被 signoff_submit 拒绝",
                res6b.get("code") != 0,
                f"code={res6b.get('code')} msg={res6b.get('msg')}",
            )

            # 6d 从库里核对 6c 的安全件 ECN：四方最新有效会签均 approved，
            #    且 QUALITY 的 approver 是 sys_user 中真实的 QUALITY 本人
            safe_ecn_id = int(s6c["ecn_id"])
            four_roles = ("ENGINEER", "QUALITY", "PURCHASE", "WORKSHOP")
            latest_by_role = {
                role: latest_effective_signoff(db, safe_ecn_id, role)
                for role in four_roles
            }
            all_four_approved = all(
                so is not None
                and str(so.status) == SignoffStatus.APPROVED.value
                for so in latest_by_role.values()
            )
            q_so = latest_by_role["QUALITY"]
            q_signer = (
                db.query(SysUser)
                .filter(
                    SysUser.username == (q_so.approver if q_so else ""),
                    SysUser.role == "QUALITY",
                )
                .first()
                if q_so is not None
                else None
            )
            check(
                "6d 安全件四方最新有效会签均 approved，质量签为真实 QUALITY 本人",
                all_four_approved and q_signer is not None,
                f"statuses={[str(latest_by_role[r].status) if latest_by_role[r] else None for r in four_roles]} "
                f"quality_approver={q_so.approver if q_so else None}",
            )

            # 7 会签 append-only + 9 驳回回流：驳回后重签，行数增加且历史 rejected 行仍在
            e7 = new_ecn(db, "pending", 0, "append")
            ctx.ecn_id = int(e7.id)
            quser_row = (
                db.query(SysUser)
                .filter(SysUser.role == "QUALITY")
                .order_by(SysUser.id)
                .first()
            )
            quser = str(quser_row.username) if quser_row else "quality1"
            rr = await a5_signoff_ledger.run_reject(ctx, "QUALITY", quser)
            res7 = unwrap(
                await tools["signoff_submit"].ainvoke(
                    {
                        "ecn_id": int(e7.id),
                        "role": "QUALITY",
                        "approver": quser,
                        "opinion": "本地复现用模拟数据｜驳回后重签",
                        "action": "确认",
                    }
                )
            )
            db.commit()
            rows7 = db.query(Signoff).filter(Signoff.ecn_id == e7.id).all()
            statuses = {str(r.status) for r in rows7}
            latest = latest_effective_signoff(db, int(e7.id), "QUALITY")
            e7_now = db.query(Ecn).filter(Ecn.id == e7.id).first()
            check(
                "7+9 驳回回流后重签：append-only 行数增加、rejected 历史行仍在、清单回可编辑",
                rr.ok
                and res7.get("code") == 0
                and len(rows7) == 2
                and statuses == {SignoffStatus.REJECTED.value, SignoffStatus.APPROVED.value}
                and latest is not None
                and latest.status == SignoffStatus.APPROVED.value
                and str(e7_now.status) == "draft",
                f"rows={len(rows7)} statuses={sorted(statuses)} ecn_status={e7_now.status}",
            )
        finally:
            db.close()

    passed = sum(1 for _name, ok, _detail in _CHECKS if ok)
    failed = len(_CHECKS) - passed
    print("-" * 64)
    print(f"D4 端到端实测：PASS {passed} / FAIL {failed}")
    print("说明：全部为本地复现用模拟数据；造的演示记录保留，未删表/清表/删数据。")
    return 0 if failed == 0 else 1


def cli() -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="D4 端到端实测")
    parser.add_argument(
        "--no-llm", action="store_true", help="跳过真实 Qwen 场景（纯规则，最快）"
    )
    parser.add_argument(
        "--llm-timeout",
        type=float,
        default=None,
        help="覆盖模型单次调用硬超时秒数（缺省沿用 llm.py 的 90 / ECN_LLM_TIMEOUT）",
    )
    args = parser.parse_args()
    return asyncio.run(main(args.no_llm, args.llm_timeout))


if __name__ == "__main__":
    raise SystemExit(cli())
