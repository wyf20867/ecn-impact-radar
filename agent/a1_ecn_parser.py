# -*- coding: utf-8 -*-
"""A1｜ECN 要点解析（流程图节点 ①~⑥）。

① 接收 ECN 原文 → ② Qwen LCEL chain 抽取要点（part_no/version/摘要/关键词），
失败回退正则规则 → ③ 结构化校验（零件号/版本/标题非空）→ ④ ecn_no 查重 →
⑤ 创建 ECN 主记录 status=draft（SQLAlchemy 直连，MCP 没有建 ECN 的工具）→
⑥ 输出要点包给 A2。
兜底：查重冲突转人工、抽取失败用正则取零件号；PLM 存在性校验失败不阻断录入。

模型只做抽取；零件号/版本是否合法、能否建单、能否推进状态一律由确定性规则判定。
设计红线：**模型输出的零件号可能把 ECN 编号误当零件号，关键字段不得由模型决定；
模型只做抽取建议与解释。** part_no / version / ecn_no 一律以规则抽取与正则校验结果为准。
写操作落 ``ecn.*``。工具调用：至少一次 ``bom_neighborhood_query`` 校验零件号在
只读 PLM 快照中的存在性，结果记进运行记录。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from base import AgentResult, Ecn, EcnStatus, RunContext, record
from llm import extract_chain, safe_json_invoke
from mcp_client import list_of, unwrap

ECN_NO_RE = re.compile(r"ECN-[A-Za-z0-9][A-Za-z0-9-]*", re.I)
PART_RE = re.compile(r"\b([A-Z][A-Z0-9]*(?:-[A-Z0-9]+){1,4})\b")
VERSION_RE = re.compile(r"(?:版本|version|ver|rev|/)\s*([A-Za-z0-9]{1,4})\b", re.I)


def _rule_extract(text: str) -> dict[str, Any]:
    """规则兜底：正则取零件号/版本/ECN 号，拼出摘要与要点关键词。"""
    ecn_m = ECN_NO_RE.search(text)
    rest = ECN_NO_RE.sub(" ", text)
    pm = PART_RE.search(rest)
    vm = VERSION_RE.search(text)
    part_no = pm.group(1) if pm else ""
    version = vm.group(1) if vm else "A"
    keywords = [k for k in (part_no, "作业指导书", "装配", "变更") if k]
    return {
        "ecn_no": ecn_m.group(0) if ecn_m else "",
        "part_no": part_no,
        "version": version,
        "summary": text.strip()[:120],
        "keywords": keywords,
    }


def _correct(parsed: dict[str, Any], fallback: dict[str, Any], text: str) -> dict[str, Any]:
    """模型抽取结果的结构化校正：关键字段以确定性规则为准，模型只贡献解释。

    设计红线：**模型输出的零件号可能把 ECN 编号误当零件号，关键字段不得由模型决定；
    模型只做抽取建议与解释。** 实测 qwen3.5:2b 会把 ECN-xxx 当 part_no，也会把
    ECN 编号误当 version，因此：
    - part_no / version / ecn_no 一律以规则抽取 / 正则校验结果为准（out 用 fallback 打底）；
      模型给的 part_no 只是「建议」，必须同时通过 PART_RE 完整校验、与原文一致、
      不是 ECN 编号、且与规则值相同，才被当作一次「确认」；任一不满足就用 fallback 值；
    - ecn_no 绝不采信模型（短 prompt 本就不产出该字段），固定取规则正则结果；
    - keywords / summary 属解释性字段，允许用模型结果，仅做类型与长度约束。
    """
    out = dict(fallback)  # ① 规则值打底：关键字段默认就是确定性规则的结果

    # ② part_no：模型只给建议，过不了校验闸门就保持规则值，不由模型决定
    part = str(parsed.get("part_no", "")).strip()
    part_valid = bool(
        part
        and not part.upper().startswith("ECN")
        and PART_RE.fullmatch(part)
        and part in text
        and part == fallback["part_no"]
    )
    if part_valid:
        out["part_no"] = part  # 与规则值一致，仅作确认，值仍是规则值
    # else: 保持 fallback["part_no"]

    # ③ version：同样以规则为准，仅当建议通过校验且与规则值一致才确认
    ver = str(parsed.get("version", "")).strip()
    if (
        ver
        and not ver.upper().startswith("ECN")
        and re.fullmatch(r"[A-Za-z0-9]{1,4}", ver)
        and ver in text
        and ver == fallback["version"]
    ):
        out["version"] = ver

    # ④ ecn_no：绝不采信模型，固定取规则正则结果（红线）
    out["ecn_no"] = fallback["ecn_no"]

    # ⑤ 解释性字段 keywords / summary：允许用模型结果，做类型与长度约束
    kws = parsed.get("keywords")
    if isinstance(kws, list):
        cleaned = [str(k).strip() for k in kws if str(k).strip()][:5]
        if cleaned:
            out["keywords"] = cleaned
    summary = str(parsed.get("summary", "")).strip()
    if summary:
        out["summary"] = summary[:200]
    return out


async def run(ctx: RunContext, ecn_text: str, *, persist: bool = True) -> AgentResult:
    """执行 A1，返回要点包 AgentResult。

    persist=False 供只读预核对用：不建 ECN 草稿、不写库，仅返回要点包；
    A2/A3 仍能用要点里的零件号/版本做邻域与 RAG 召回（历史同类 ECN 检索退为空，
    不影响预览目的）。默认 True 保持既有流水线行为不变。
    """
    # ② 模型抽取（只给建议/解释）；失败或 use_llm=False 时回退正则规则；
    #    关键字段在 _correct 里一律以规则为准，模型不决定 part_no/version/ecn_no
    fallback = _rule_extract(ecn_text)
    parsed, mode = await safe_json_invoke(
        extract_chain(), {"ecn_text": ecn_text}, fallback, enabled=ctx.use_llm
    )
    points = _correct(parsed, fallback, ecn_text)

    part_no = str(points["part_no"]).strip()
    version = str(points["version"]).strip()
    ecn_no = str(fallback["ecn_no"]).strip() or (
        "ECN-D4-" + datetime.now().strftime("%Y%m%d%H%M%S%f")
    )
    title = "本地复现用模拟数据｜" + str(points["summary"] or ecn_text)[:100]

    # ③ 结构化校验：零件号 / 版本 / 标题非空，缺零件号转人工
    if not part_no or not version or not title:
        return AgentResult(
            agent_id="A1",
            ok=False,
            payload={"need_human": True, "part_no": part_no, "version": version},
            errors=["结构化校验失败：零件号/版本/标题不能为空，转人工录入"],
            llm_mode=mode,
        )

    # 工具：bom_neighborhood_query 做零件号在只读 PLM 快照中的存在性校验（结果入运行记录）
    plm: dict[str, Any] = {"code": None, "candidate_count": 0, "plm_snapshot": ""}
    tool_used = False
    tool_args = {"part_no": part_no, "version": version, "depth": 2}
    try:
        raw = await ctx.tools["bom_neighborhood_query"].ainvoke(tool_args)
        res = unwrap(raw)
        data = res.get("data", res)
        plm = {
            "code": res.get("code"),
            "candidate_count": len(list_of(res, "candidates")),
            "plm_snapshot": data.get("plm_snapshot", "") if isinstance(data, dict) else "",
            "plm_exists": res.get("code") == 0,
        }
        tool_used = True
    except Exception as exc:  # 兜底：PLM 校验失败不阻断录入，仅留痕
        plm["error"] = str(exc)[:120]

    # ④ ecn_no 查重：冲突转人工，不覆盖已有单据
    dup = ctx.db.query(Ecn).filter(Ecn.ecn_no == ecn_no).first()
    if dup is not None:
        record(
            ctx,
            agent_id="A1",
            task_judgement="抽取要点后按 ecn_no 查重，发现重复，停止建单转人工",
            tool_choice="bom_neighborhood_query（只读 PLM 存在性校验，查重前已完成）",
            call_args=tool_args,
            call_result={"plm": plm, "duplicate_ecn_no": ecn_no},
            writes=[],
            failure_handling="ecn_no 查重冲突转人工，不新建、不覆盖",
            llm_mode=mode,
            tool_names=["bom_neighborhood_query"] if tool_used else [],
        )
        return AgentResult(
            agent_id="A1",
            ok=False,
            payload={"need_human": True, "ecn_no": ecn_no, "plm_check": plm},
            errors=[f"ecn_no {ecn_no} 已存在，查重冲突转人工处理"],
            llm_mode=mode,
        )

    # ⑤ 创建 ECN 主记录 status=draft（SQLAlchemy 直连；MCP 无建 ECN 工具）
    # persist=False（只读预核对）：不建单、不写库，用哨兵 id=-1 让历史同类检索退为空。
    if persist:
        ecn = Ecn(
            ecn_no=ecn_no,
            title=title,
            part_no=part_no,
            part_version=version,
            summary="本地复现用模拟数据｜" + str(points["summary"])[:200],
            safety_flag=ctx.safety_flag,
            status=EcnStatus.DRAFT.value,
            created_by=ctx.confirmed_by or "local-repro",
        )
        ctx.db.add(ecn)
        ctx.db.commit()
        ctx.ecn_id = int(ecn.id)
    else:
        ctx.ecn_id = -1  # 哨兵：非真实记录，A2 历史检索查不到，符合预览只读
    # 写回共享上下文，供 A2/A3/A4/A5 使用
    ctx.ecn_no = ecn_no
    ctx.part_no = part_no
    ctx.part_version = version
    ctx.title = title

    # ⑥ 输出要点包给 A2
    payload = {
        "ecn_no": ecn_no,
        "ecn_id": ctx.ecn_id,
        "part_no": part_no,
        "part_version": version,
        "title": title,
        "summary": points["summary"],
        "keywords": points["keywords"],
        "safety_flag": ctx.safety_flag,
        "plm_check": plm,
    }
    record(
        ctx,
        agent_id="A1",
        task_judgement="录入原文→抽取要点→结构化校验→查重→建 draft 主记录→出要点包",
        tool_choice="bom_neighborhood_query（只读 PLM 快照零件号存在性校验）",
        call_args=tool_args,
        call_result=plm,
        writes=["ecn.* 新增一行 status=draft（SQLAlchemy 直连）"] if persist else [],  # 只读预核对不建单、零写入
        failure_handling="模型解析失败/超时回退正则；查重冲突转人工；PLM 校验失败不阻断",
        llm_mode=mode,
        tool_names=["bom_neighborhood_query"] if tool_used else [],
    )
    return AgentResult(
        agent_id="A1",
        ok=True,
        payload=payload,
        writes=["ecn.*"],
        tool_calls=[{"tool": "bom_neighborhood_query", "args": tool_args, "code": plm.get("code")}],
        llm_mode=mode,
    )
