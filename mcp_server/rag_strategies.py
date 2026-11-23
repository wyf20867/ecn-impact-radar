# -*- coding: utf-8 -*-
"""项目二·RAG 检索策略（纯增量、确定性、离线）。

四层分工（AdvanceRAG）：同一策略在真实检索阶段生效，而非只在最后排序。

- 检索前 ``query_expand``：embed 之前改写 query 文本（同义词族离线确定性扩展），
  入口为纯函数 :func:`expanded_query`；未启用时原样返回 query。
- 检索中 ``hybrid_lexical``：向量召回后、排序前做字面词项分融合，入口
  :func:`apply_retrieval_stage`。
- 检索后 ``rule_rerank``：依据齐全 / 文档类型 / 版本加权重排。
- 进阶 ``kg_boost``：图谱补位命中排序优先级提升（score 仍为 0）。

默认行为：未设置环境变量 ``ECN_RAG_STRATEGIES`` 且无运行期开关时，``get_enabled()``
返回空列表，server._doc_search 的排序/融合与改造前逐字节一致。

关于跨进程：MCP server 由 stdio 子进程拉起（agent/mcp_client.py 只透传 DB_URL/TZ/
PYTHONUNBUFFERED），后端进程里改的模块级变量子进程看不到。因此开关在修改内存变量的
同时，落到系统临时目录的一个极小 JSON 状态文件；子进程每次 get_enabled() 都以该文件
为准。该文件不是业务表、不落项目库、不引入外部服务，删除它即回到环境变量默认值。
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable

# 策略函数签名：只接收 _collect_hits 产生的 hit 列表，返回同结构列表。
# 约定：只能改 score 或加排序偏置，绝不改 file_name / page / chunk_id（依据与回链口径）。
StrategyFn = Callable[[list[dict[str, Any]]], list[dict[str, Any]]]

# 排序偏置的临时字段名：kg_boost 用它提高图谱补位次序，同时保持 score=0 的语义；
# 返回调用方前由 strip_internal() 剔除，对外 hit 结构不变。
_RANK_BOOST = "__rank_boost"

# 至少 4 个可选策略的元数据（id/label/desc）。
STRATEGIES: list[dict[str, str]] = [
    {
        "id": "hybrid_lexical",
        "label": "字面分与向量分融合",
        "desc": "按命中正文的工艺词项频次算确定性字面分，与向量相似度加权融合（图谱补位 score=0 不动）。",
    },
    {
        "id": "query_expand",
        "label": "查询词同义补齐",
        "desc": "按同义词族覆盖度给命中小幅加权，等价于查询词扩展后的召回偏好，离线无模型。",
    },
    {
        "id": "rule_rerank",
        "label": "依据齐全规则重排",
        "desc": "零件号/版本/文档类型/依据齐全度加权，优先展示可回链且信息完整的命中。",
    },
    {
        "id": "kg_boost",
        "label": "知识图谱补位增强",
        "desc": "提高 source=kg 命中的排序优先级；只改次序不改 score，图谱补位仍保持 score=0。",
    },
]

# AdvanceRAG 分层归属：pre=检索前 / mid=检索中 / post=检索后 / advance=进阶。
# 单独成表而不塞进 STRATEGIES，避免改变 /docs/strategies 既有返回字段（默认行为不变）。
STRATEGY_LAYERS: dict[str, str] = {
    "query_expand": "pre",
    "hybrid_lexical": "mid",
    "rule_rerank": "post",
    "kg_boost": "advance",
}

_VALID_IDS: frozenset[str] = frozenset(s["id"] for s in STRATEGIES)
_LOCK = threading.RLock()


def layer_of(strategy_id: str) -> str | None:
    """返回策略所属检索阶段；未知 id 返回 None。"""
    return STRATEGY_LAYERS.get(str(strategy_id).strip())


def describe_layers() -> dict[str, list[str]]:
    """按阶段分组返回策略 id，供评估对比导出等离线工具说明本次分层口径。"""
    groups: dict[str, list[str]] = {"pre": [], "mid": [], "post": [], "advance": []}
    for sid in (s["id"] for s in STRATEGIES):
        layer = STRATEGY_LAYERS.get(sid)
        if layer in groups:
            groups[layer].append(sid)
    return groups

# 运行期状态文件：放在系统临时目录，文件名带项目根哈希，避免不同项目/不同用户串扰。
_ROOT = Path(__file__).resolve().parent.parent
_STATE_FILE = Path(tempfile.gettempdir()) / (
    "ecn_rag_strategies_" + hashlib.sha256(str(_ROOT).encode("utf-8")).hexdigest()[:12] + ".json"
)

# 确定性词表：字面分 / 同义覆盖 / 规则加权全部离线计算，不下载模型、不联网。
_LEXICAL_TERMS: tuple[str, ...] = (
    "作业", "工序", "扭矩", "检具", "压装", "装配", "尺寸", "公差",
    "点检", "测试", "版本", "材质", "密封圈", "导向销", "替代", "首件", "记录",
)
_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("密封圈", "密封垫", "O形圈"),
    ("扭矩", "力矩", "拧紧力"),
    ("检具", "量具", "通止规"),
    ("作业指导书", "WI", "工艺规程"),
    ("工序卡", "PC"),
    ("换版", "版本", "替代"),
    ("气密", "密封性", "泄漏"),
)
_PRIMARY_DOC_PREFIXES: tuple[str, ...] = ("WI-", "PC-")


# ---------------------------------------------------------------------------
# 开关：模块级变量 + 线程锁；非法 id 忽略；默认值来自 ECN_RAG_STRATEGIES
# ---------------------------------------------------------------------------
def _sanitize(ids: Any) -> list[str]:
    """只保留合法策略 id，去重且保持调用方给定的顺序；非法 id 静默忽略。"""
    out: list[str] = []
    for raw in ids or []:
        sid = str(raw).strip()
        if sid in _VALID_IDS and sid not in out:
            out.append(sid)
    return out


def _read_state_file() -> list[str] | None:
    """读跨进程状态文件；不存在 / 损坏时返回 None（调用方回退到内存值）。"""
    try:
        payload = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    if isinstance(payload, dict) and isinstance(payload.get("enabled"), list):
        return _sanitize(payload["enabled"])
    return None


def _write_state_file(ids: list[str]) -> None:
    """写跨进程状态文件（原子替换，避免子进程读到半截 JSON）；失败时退化为纯进程内开关。"""
    tmp = _STATE_FILE.with_name(
        f"{_STATE_FILE.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        tmp.write_text(
            json.dumps({"enabled": ids}, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(tmp, _STATE_FILE)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _default_enabled() -> list[str]:
    """默认值：环境变量 ECN_RAG_STRATEGIES（逗号分隔）；未设置则空列表。"""
    raw = os.environ.get("ECN_RAG_STRATEGIES", "")
    return _sanitize([part.strip() for part in raw.split(",") if part.strip()])


_enabled: list[str] = _default_enabled()
_disk_at_import = _read_state_file()
if _disk_at_import is not None:  # 子进程启动时继承当前开关状态
    _enabled = _disk_at_import


def get_enabled() -> list[str]:
    """返回当前启用的策略 id 列表（副本）。磁盘状态优先，保证 MCP 子进程同步。"""
    with _LOCK:
        disk = _read_state_file()
        if disk is not None:
            _enabled[:] = disk
        return list(_enabled)


def set_enabled(ids: list[str]) -> list[str]:
    """设置启用策略；非法 id 忽略，返回实际生效列表。进程内立即生效并同步子进程。"""
    clean = _sanitize(ids)
    with _LOCK:
        _enabled[:] = clean
        _write_state_file(clean)
        return list(_enabled)


def describe_pipeline() -> dict[str, Any]:
    """给前端的策略流水线描述：模块数 >= 3，enabled 与开关一致。

    layer 标注该策略生效的检索阶段（pre=检索前 / mid=检索中 / post=检索后 /
    advance=进阶），供前端直观展示 AdvanceRAG 的四层覆盖；纯展示字段，
    不参与任何检索逻辑与基线判定。
    """
    enabled = get_enabled()
    modules = [
        {
            "id": s["id"],
            "label": s["label"],
            "desc": s["desc"],
            "layer": STRATEGY_LAYERS.get(s["id"], "post"),
            "enabled": s["id"] in enabled,
        }
        for s in STRATEGIES
    ]
    return {"modules": modules, "enabled": enabled, "layers": describe_layers()}


# ---------------------------------------------------------------------------
# 检索前：query 改写（纯函数，embed 之前调用）
# ---------------------------------------------------------------------------
def expanded_query(query: str, enabled: list[str] | None = None) -> str:
    """检索前同义词扩展：命中同义词族时把该族其余词追加到 query 文本末尾。

    确定性、离线、无模型：仅用内置 ``_SYNONYM_GROUPS``。``enabled`` 为空（或未启用
    ``query_expand``）时**逐字节原样返回** ``query``，保证基线检索结果完全一致。
    """
    text = str(query or "")
    ids = get_enabled() if enabled is None else _sanitize(enabled)
    if "query_expand" not in ids:
        return text
    extras: list[str] = []
    for group in _SYNONYM_GROUPS:
        if any(term in text for term in group):
            for term in group:
                if term not in text and term not in extras:
                    extras.append(term)
    return (text + " " + " ".join(extras)).strip() if extras else text


# ---------------------------------------------------------------------------
# 纯函数策略：输入 hit 列表，输出同结构列表（确定性、离线、不改依据字段）
# ---------------------------------------------------------------------------
def _hit_score(hit: dict[str, Any]) -> float:
    """取命中分值；图谱补位为 0，策略一律不伪造其相似度。"""
    try:
        return float(hit.get("score") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _with_score(hit: dict[str, Any], score: float) -> dict[str, Any]:
    """复制命中并只替换 score；零分（图谱补位）保持原样不动。"""
    if _hit_score(hit) <= 0:
        return dict(hit)
    return {**hit, "score": round(score, 4)}


def hybrid_lexical(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """检索中：字面 BM25 式词项频次分与向量分融合：向量 0.85 + 字面 0.15。

    在向量召回后、回链与最终排序前调用（见 :func:`apply_retrieval_stage`），
    让融合分参与本次召回的排序与截断，而不是只在末尾做排序偏置。
    """
    fused: list[dict[str, Any]] = []
    for hit in hits:
        text = str(hit.get("excerpt") or "")
        term_hits = sum(1 for term in _LEXICAL_TERMS if term in text)
        lexical = round(min(term_hits, 8) / 8.0, 4)  # 0..1 的确定性词项分
        fused.append(_with_score(hit, _hit_score(hit) * 0.85 + lexical * 0.15))
    return fused


def query_expand(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同义词族覆盖度加权（旧版召回偏置，保留供历史调用）。

    AdvanceRAG 下 ``query_expand`` 已归为「检索前」，实际生效路径是
    :func:`expanded_query` 改写 embed 输入；流水线不再调用本函数。
    """
    out: list[dict[str, Any]] = []
    for hit in hits:
        text = str(hit.get("excerpt") or "")
        covered = sum(
            1 for group in _SYNONYM_GROUPS if any(term in text for term in group)
        )
        bonus = round(min(covered, 5) * 0.01, 4)
        out.append(_with_score(hit, _hit_score(hit) + bonus))
    return out


def rule_rerank(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """规则重排：依据齐全 + 文档类型（WI/PC）+ 零件/版本齐全加权。"""
    out: list[dict[str, Any]] = []
    for hit in hits:
        file_name = str(hit.get("file_name") or "").strip()
        page = str(hit.get("page") or "").strip()
        bonus = 0.0
        # 依据出处唯一口径：file_name + page 均非空才加权（不伪造出处）
        if file_name and page:
            bonus += 0.01
        if str(hit.get("part_no") or "").strip():
            bonus += 0.02
        if str(hit.get("doc_version") or "").strip():
            bonus += 0.01
        if file_name.startswith(_PRIMARY_DOC_PREFIXES):
            bonus += 0.03
        out.append(_with_score(hit, _hit_score(hit) + bonus))
    return out


def kg_boost(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """图谱补位增强：只给 source=kg 的命中加排序偏置，score 仍为 0。"""
    out: list[dict[str, Any]] = []
    for hit in hits:
        if str(hit.get("source") or "") == "kg":
            out.append({**hit, _RANK_BOOST: 1.0})
        else:
            out.append(dict(hit))
    return out


_STRATEGY_FUNCS: dict[str, StrategyFn] = {
    "hybrid_lexical": hybrid_lexical,
    "query_expand": query_expand,
    "rule_rerank": rule_rerank,
    "kg_boost": kg_boost,
}


def apply_strategies(
    hits: list[dict[str, Any]], enabled: list[str] | None = None
) -> list[dict[str, Any]]:
    """按启用顺序依次变换命中（保留的通用全链入口）；未启用时原样返回。

    server._doc_search 已改为按阶段调用 :func:`apply_retrieval_stage` 与
    :func:`apply_rank_stage`，避免 pre/mid 层策略被重复应用。
    """
    ids = get_enabled() if enabled is None else _sanitize(enabled)
    current = list(hits)
    for sid in ids:
        fn = _STRATEGY_FUNCS.get(sid)
        if fn is not None:
            current = fn(current)
    return current


def apply_retrieval_stage(
    hits: list[dict[str, Any]], enabled: list[str] | None = None
) -> list[dict[str, Any]]:
    """检索中阶段：只跑 mid 层策略（hybrid_lexical）。

    调用点在向量召回之后、回链校验与最终排序之前；未启用 mid 层策略时原样返回，
    保证默认排序与改造前逐字节一致。
    """
    ids = get_enabled() if enabled is None else _sanitize(enabled)
    current = list(hits)
    for sid in ids:
        if STRATEGY_LAYERS.get(sid) != "mid":
            continue
        fn = _STRATEGY_FUNCS.get(sid)
        if fn is not None:
            current = fn(current)
    return current


def apply_rank_stage(
    hits: list[dict[str, Any]], enabled: list[str] | None = None
) -> list[dict[str, Any]]:
    """检索后 + 进阶阶段：只跑 post / advance 层（rule_rerank / kg_boost）。

    与 :func:`apply_strategies` 的区别是明确排除 pre（query_expand）与 mid
    （hybrid_lexical），避免同一策略在两个检索阶段被重复计入。
    """
    ids = get_enabled() if enabled is None else _sanitize(enabled)
    current = list(hits)
    for sid in ids:
        if STRATEGY_LAYERS.get(sid) not in ("post", "advance"):
            continue
        fn = _STRATEGY_FUNCS.get(sid)
        if fn is not None:
            current = fn(current)
    return current


def rank_boost(hit: dict[str, Any]) -> float:
    """供最终排序使用的偏置值：无偏置时恒为 0（默认排序不变）。"""
    try:
        return float(hit.get(_RANK_BOOST) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def strip_internal(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """剔除内部排序字段，保证对外 hit 结构与改造前完全一致。"""
    return [{k: v for k, v in hit.items() if k != _RANK_BOOST} for hit in hits]
