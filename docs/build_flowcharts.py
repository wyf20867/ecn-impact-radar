# -*- coding: utf-8 -*-
"""D4：生成 5 张智能体流程图（SVG）与汇总预览页。

交付物是 SVG 文件本身（可单独打开 / 放进 PPT / 视频里逐张讲），本脚本只是
保证 5 张图样式统一、节点编号与 `agent/a*.py` 文件头注释一一对应的复现工具。

运行：uv run python docs/build_flowcharts.py
"""
from __future__ import annotations

from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent / "assets" / "flowcharts"

# 节点类型 → 颜色。浅色主题，深色文字，打印与投屏都清楚。
COLORS: dict[str, str] = {
    "input": "#2563eb",     # 输入 / 交接
    "llm": "#7c3aed",       # 本地大模型（只解释，不决策）
    "mcp": "#0891b2",       # MCP 工具调用
    "rule": "#ea580c",      # 确定性业务规则
    "write": "#059669",     # 写操作落库
    "human": "#dc2626",     # 人工确认 / 人工签字 / 人工发布
    "fallback": "#64748b",  # 失败兜底
}
TYPE_LABEL: dict[str, str] = {
    "input": "输入 / 交接",
    "llm": "本地 Qwen（只解释不决策）",
    "mcp": "MCP 工具",
    "rule": "确定性规则",
    "write": "写操作落库",
    "human": "人工确认点",
    "fallback": "失败兜底",
}

# 每个节点：(编号, 名称, 作用说明, 类型, 右侧「工具 / 落点」标签, 补充说明)
Node = tuple[str, str, str, str, str, str]

FLOWS: list[dict[str, object]] = [
    {
        "id": "A1",
        "title": "A1 · ECN 要点解析",
        "subtitle": "把一份变更通知变成结构化要点包，并创建 ECN 主记录（draft）",
        "nodes": [
            ("①", "接收 ECN 变更通知原文", "工艺员录入变更文本，这是整条影响核对链的唯一入口", "input", "入口 / 人工录入", "不做任何自动发布"),
            ("②", "本地 Qwen 抽取要点", "qwen3.5:2b 抽出 part_no / version / 变更摘要 / 检索关键词；只做解释，不做业务决策", "llm", "ChatOllama + LCEL", "LangChain 编排"),
            ("③", "结构化校验与规则兜底", "零件号 / 版本 / 标题非空；模型超时或解析失败回退正则，标注 rule_fallback", "rule", "llm.py safe_json_invoke", "模型不可用不阻断链路"),
            ("④", "PLM 快照存在性校验", "调 MCP 业务库只读工具，确认零件号在只读导出快照中存在", "mcp", "bom_neighborhood_query", "PLM 只读，绝不改写"),
            ("⑤", "ecn_no 查重", "唯一键冲突转人工，不覆盖已有 ECN 记录", "rule", "ecn.ecn_no 唯一", "防止重复建单"),
            ("⑥", "创建 ECN 主记录", "写入 ecn.*，状态固定为 draft；safety_flag 由人工标注而非模型猜测", "write", "ecn.status = draft", "本智能体的写操作落点"),
            ("⑦", "输出要点包", "把 ecn_id / part_no / version / keywords 交给 A2", "input", "A1 → A2", "结构化交接"),
            ("⑧", "失败兜底", "查重冲突、抽取失败、零件号不存在分别转人工录入，样本进 badcase", "fallback", "人工 / badcase", "工具连败两次停止重试"),
        ],
    },
    {
        "id": "A2",
        "title": "A2 · BOM 邻域查询",
        "subtitle": "从只读 PLM 导出与历史同类 ECN 中，召回「宁可多列不可漏列」的候选影响对象",
        "nodes": [
            ("①", "接收要点包", "从 A1 拿到 ecn_id / part_no / version / keywords", "input", "A1 → A2", "窄角色，不扩成通用助手"),
            ("②", "选择业务库工具", "只读 PLM 导出快照 + MySQL 中历史同类零件的影响项", "mcp", "bom_neighborhood_query", "业务数据库工具"),
            ("③", "设定调用参数", "part_no / version / depth=2；不做 18 万行 BOM 全图遍历", "rule", "depth 可降级", "性能护栏"),
            ("④", "双向邻域展开", "父项与子项双向查找、版本不硬过滤、替代料一并列出", "mcp", "召回优先", "误列可接受"),
            ("⑤", "历史同类 ECN 候选", "全状态列出历史影响项，宁可多列不可漏列", "mcp", "impact_item 历史", "漏列不可接受"),
            ("⑥", "两类必列兜底补列", "BOM_NODE 与 WORK_INSTRUCTION 缺任一类主动补列", "rule", "第 5 问 B", "对应漏列指导书事故"),
            ("⑦", "标记 evidence_ready=False", "BOM 行号不能当依据出处，页码留空待 A3 补齐", "rule", "第 1 / 6 问 A", "依据唯一口径"),
            ("⑧", "输出候选集 + 失败兜底", "超时缩 depth；工具连败两次停止重试、转人工录入", "fallback", "A2 → A3", "候选计数可观察"),
        ],
    },
    {
        "id": "A3",
        "title": "A3 · 指导书 / 工序卡检索",
        "subtitle": "用 RAG 给每条候选补上「文件 + 页码」，让影响项可回链、可点开核对",
        "nodes": [
            ("①", "接收候选集", "逐条找出 evidence_ready=False 的缺依据候选", "input", "A2 → A3", "只处理缺依据项"),
            ("②", "构造检索词", "可用 Qwen 生成检索短语；失败回退 A1 的要点关键词", "llm", "ChatOllama（可选）", "只解释不决策"),
            ("③", "调 RAG 工具", "Chroma 离线字符 bigram 向量检索按页分块的工艺文档", "mcp", "doc_search", "本项目唯一 RAG 工具"),
            ("④", "过滤可回链命中", "file_name 与 page 必须同时非空，否则该命中直接丢弃", "rule", "依据唯一口径", "BOM 行号仅补充定位"),
            ("⑤", "补齐依据出处", "命中写入 evidence_file / evidence_page，附带 chunk_id 与 score", "write", "impact_item.evidence_*", "经 A4 统一落库"),
            ("⑥", "低分 / 无命中标记", "标 evidence_missing，禁止进入待签清单，转人工补录", "rule", "阈值往多列偏", "不伪造依据"),
            ("⑦", "输出带依据候选集", "交给 A4 合并，每条附文件、页码、分块与得分", "input", "A3 → A4", "可回链可点开"),
            ("⑧", "失败兜底", "RAG 无命中或检索异常时转人工补录，样本进 badcase 集", "fallback", "人工 / badcase", "不做语义泛化承诺"),
        ],
    },
    {
        "id": "A4",
        "title": "A4 · 影响清单合并",
        "subtitle": "去重合并、写出影响项，并把人工确认闸门卡在提交会签之前",
        "nodes": [
            ("①", "接收带依据候选集", "合并 A2 的候选与 A3 补齐的依据出处", "input", "A3 → A4", "清单唯一来源"),
            ("②", "按 (ecn_id, object_ref) 去重", "同对象多来源只保留一条，依据取最全的那条", "rule", "联合唯一键", "避免重复列"),
            ("③", "必列类型校验", "BOM_NODE + WORK_INSTRUCTION 缺任一类即拒绝提交", "rule", "第 5 问 B", "assert_submit_rules"),
            ("④", "写影响项 draft", "MCP 写工具整批落库；任一缺依据则整批拒绝、零行落库", "mcp", "impact_item_write", "status = draft"),
            ("⑤", "人工确认闸门", "工艺员逐条增删改并勾选确认；默认拒绝，未确认一律停在 draft", "human", "提交会签之前", "题面红线：人工确认点"),
            ("⑥", "输出待确认清单", "每条列出对象 / 依据文件+页码 / 来源，供人核对", "human", "人可读清单", "漏列不可接受"),
            ("⑦", "规则校验并提交", "assert_submit_rules 逐条依据 + 必列类型，再 assert_transition", "rule", "复用后端 rules.py", "不另造状态机"),
            ("⑧", "推进 pending + 基线事件", "ecn.status draft→pending；change_log 记 action=提交会签", "write", "第 11 问 A 取数点", "纯编制时长基线"),
            ("⑨", "失败兜底", "漏列 / 无依据 / 未确认一律停在 draft，绝不推进状态", "fallback", "停 draft", "不许绕过闸门"),
        ],
    },
    {
        "id": "A5",
        "title": "A5 · 会签与台账",
        "subtitle": "四方依次会签、安全件强拦截、登记台账，发布权始终留在人手里",
        "nodes": [
            ("①", "接收 pending ECN", "只在 A4 人工确认通过后启动", "input", "A4 → A5", "不自动启动"),
            ("②", "四方会签顺序", "工艺 → 质量 → 采购 → 车间，按 SIGNOFF_ORDER 逐一进行", "rule", "第 9 问 A", "顺序强约束"),
            ("③", "逐方会签 append-only", "MCP 写工具每次 INSERT 新行，绝不覆盖历史留痕", "mcp", "signoff_submit", "往返轮次可统计"),
            ("④", "签字人校验", "approver 真实存在、角色匹配；ADMIN 与跨角色代签一律拒绝", "rule", "第 4 问 A", "管理员不可代改"),
            ("⑤", "安全件强拦截", "质量签是进 logged 的必要条件而非排他条件；缺本人签 1008", "rule", "assert_quality_sign_for_logged", "必要条件 ≠ 排他"),
            ("⑥", "四方齐签判定", "每方最新一条有效会签全 approved，才允许 pending→signed", "rule", "latest_effective_signoff", "单人一次不算齐签"),
            ("⑦", "登记台账", "MCP 写 change_log，再 signed→logged", "mcp", "change_log_write", "台账留痕"),
            ("⑧", "人工发布", "仅显式 publish + 真实发布人，logged→published；默认停 logged", "human", "不自动发布", "发布权在人"),
            ("⑨", "驳回回流", "rejected 留痕保留，pending→draft，影响项回可编辑", "write", "留痕不丢", "清单重算"),
            ("⑩", "失败兜底", "缺质量签 / 假签 / 未齐签 / 未显式发布，均停在对应状态", "fallback", "停在对应状态", "不跳步"),
        ],
    },
]


def wrap(text: str, limit: int = 46) -> list[str]:
    """中文按字数折行，保证作用说明在节点里不被截断。"""
    lines: list[str] = []
    buf = ""
    for ch in text:
        buf += ch
        if len(buf) >= limit:
            lines.append(buf)
            buf = ""
    if buf:
        lines.append(buf)
    return lines[:2]


def svg_for(flow: dict[str, object], index: int) -> str:
    nodes: list[Node] = list(flow["nodes"])  # type: ignore[arg-type]
    n = len(nodes)
    header_h = 104
    start_y = 128
    step = 100
    node_h = 84
    node_x, node_w = 48, 700
    tag_x, tag_w = 768, 224
    height = start_y + n * step + 88
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 {height}" width="1040" height="{height}" '
        f'font-family="Microsoft YaHei, PingFang SC, Noto Sans CJK SC, sans-serif">',
        f'<rect width="1040" height="{height}" fill="#f7f9fc"/>',
        # 顶部标题区
        '<rect x="0" y="0" width="1040" height="88" fill="#ffffff"/>',
        '<rect x="0" y="0" width="1040" height="4" fill="#1e3a5f"/>',
        f'<text x="48" y="46" font-size="25" font-weight="700" fill="#1f2937">{escape(str(flow["title"]))}</text>',
        f'<text x="48" y="74" font-size="13" fill="#64748b">{escape(str(flow["subtitle"]))}</text>',
        f'<rect x="856" y="28" width="136" height="32" rx="16" fill="#eef2f8" stroke="#d8e0ec"/>',
        f'<text x="924" y="49" font-size="13" fill="#334155" text-anchor="middle">D4 · 智能体 {index}/5</text>',
    ]
    for i, (num, name, effect, kind, tag, extra) in enumerate(nodes):
        y = start_y + i * step
        color = COLORS[kind]
        # 节点主体
        parts.append(
            f'<rect x="{node_x}" y="{y}" width="{node_w}" height="{node_h}" rx="10" '
            f'fill="#ffffff" stroke="#d8e0ec" stroke-width="1"/>'
        )
        parts.append(
            f'<path d="M {node_x+10} {y} h {node_w-20} a 10 10 0 0 1 10 10 v {node_h-20} '
            f'a 10 10 0 0 1 -10 10 h -{node_w-20} a 10 10 0 0 1 -10 -10 v -{node_h-20} '
            f'a 10 10 0 0 1 10 -10 z" fill="none"/>'
        )
        # 左侧色条
        parts.append(
            f'<rect x="{node_x}" y="{y+8}" width="6" height="{node_h-16}" rx="3" fill="{color}"/>'
        )
        # 编号圆
        parts.append(f'<circle cx="{node_x+42}" cy="{y+42}" r="19" fill="{color}"/>')
        parts.append(
            f'<text x="{node_x+42}" y="{y+42}" font-size="14" font-weight="700" fill="#ffffff" '
            f'text-anchor="middle" dominant-baseline="central">{escape(num)}</text>'
        )
        # 名称与作用
        parts.append(
            f'<text x="{node_x+78}" y="{y+29}" font-size="15" font-weight="700" fill="#1f2937">{escape(name)}</text>'
        )
        for j, line in enumerate(wrap(effect)):
            parts.append(
                f'<text x="{node_x+78}" y="{y+51+j*17}" font-size="12" fill="#475569">{escape(line)}</text>'
            )
        # 右侧「工具 / 落点」标签
        parts.append(
            f'<rect x="{tag_x}" y="{y}" width="{tag_w}" height="{node_h}" rx="10" '
            f'fill="{color}" fill-opacity="0.07" stroke="{color}" stroke-opacity="0.28"/>'
        )
        parts.append(
            f'<text x="{tag_x+14}" y="{y+26}" font-size="11" fill="{color}" font-weight="700">{escape(TYPE_LABEL[kind])}</text>'
        )
        parts.append(
            f'<text x="{tag_x+14}" y="{y+48}" font-size="12" fill="#334155">{escape(tag)}</text>'
        )
        parts.append(
            f'<text x="{tag_x+14}" y="{y+68}" font-size="11" fill="#64748b">{escape(extra)}</text>'
        )
        # 箭头
        if i < n - 1:
            ax = node_x + node_w // 2
            parts.append(
                f'<line x1="{ax}" y1="{y+node_h}" x2="{ax}" y2="{y+step-8}" '
                f'stroke="#94a3b8" stroke-width="2"/>'
            )
            parts.append(
                f'<polygon points="{ax-6},{y+step-10} {ax+6},{y+step-10} {ax},{y+step-2}" fill="#94a3b8"/>'
            )
    # 图例
    legend_y = start_y + n * step + 16
    parts.append(f'<rect x="48" y="{legend_y}" width="944" height="44" rx="8" fill="#ffffff" stroke="#d8e0ec"/>')
    lx = 66
    for kind, label in TYPE_LABEL.items():
        parts.append(f'<rect x="{lx}" y="{legend_y+16}" width="12" height="12" rx="3" fill="{COLORS[kind]}"/>')
        parts.append(f'<text x="{lx+18}" y="{legend_y+26}" font-size="11" fill="#475569">{escape(label)}</text>')
        lx += 24 + len(label) * 12
    parts.append('</svg>')
    return "\n".join(parts)


def build_html(files: list[str]) -> str:
    cards = "\n".join(
        f'<section><h2>{escape(f["title"])}</h2>'  # type: ignore[index]
        f'<p>{escape(f["subtitle"])}</p>'  # type: ignore[index]
        f'<img src="{path}" alt="{path}"/></section>'
        for f, path in zip(FLOWS, files)
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"/>
<title>ECN 影响雷达 · D4 五个智能体流程图</title>
<style>
body{{margin:0;background:#f7f9fc;color:#1f2937;font-family:"Microsoft YaHei","PingFang SC",sans-serif;}}
header{{padding:28px 40px;background:#fff;border-bottom:1px solid #d8e0ec;}}
h1{{margin:0 0 8px;font-size:24px;}} header p{{margin:0;color:#64748b;font-size:14px;}}
main{{max-width:1120px;margin:0 auto;padding:24px 40px 60px;}}
section{{background:#fff;border:1px solid #d8e0ec;border-radius:12px;padding:20px 24px;margin-bottom:24px;}}
h2{{margin:0 0 6px;font-size:19px;}} section p{{margin:0 0 16px;color:#64748b;font-size:13px;}}
img{{width:100%;height:auto;display:block;border:1px solid #eef2f8;border-radius:8px;}}
</style></head><body>
<header><h1>ECN 影响雷达 · D4 五个智能体流程图</h1>
<p>节点编号与 agent/a*.py 文件头注释一一对应；录制讲解视频时逐张讲节点作用；节点编号与 agent/a*.py 文件头注释一一对应。</p></header>
<main>{cards}</main></body></html>"""


def main() -> int:
    files: list[str] = []
    for i, flow in enumerate(FLOWS, start=1):
        name = f"{flow['id']}-{'ecn-parser' if i == 1 else 'bom-neighbor' if i == 2 else 'doc-retriever' if i == 3 else 'list-merger' if i == 4 else 'signoff-ledger'}.svg"
        (OUT / name).write_text(svg_for(flow, i), encoding="utf-8")
        files.append(name)
        print(f"生成 {name}（{len(list(flow['nodes']))} 个节点）")  # type: ignore[arg-type]
    (OUT / "index.html").write_text(build_html(files), encoding="utf-8")
    print("生成 index.html（5 张图汇总预览）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
