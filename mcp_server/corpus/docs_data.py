# -*- coding: utf-8 -*-
"""本地复现用模拟工艺文档语料（固定示例文本，非运行时随机生成）。

共 11 份文档，覆盖作业指导书 / 工序卡 / 检具清单 / 工艺更改说明四类，
零件号沿用 backend/seed.py 的 DEMO-PART-001 / 002 / 003 演示设定，
并刻意复现 docs/项目文档/03-数据卡.md 第 5 节的三类边界样本：
  ① 同零件号两个版本的作业指导书（WI-...-A 与 WI-...-B）；
  ② 文件名与零件号对不上、但正文文本层含零件号（SOP-GENERAL-ASSEMBLY）；
  ③ 替代料未在文件名标出、只在正文出现（配合 bom_snapshot.csv 的 ...-01R 行）。

file_name 是「依据出处」的元数据标识（本地不落真实 PDF），原文以内联固定文本
形式提供；每页文本开头都标注「本地复现用模拟数据」。page 支持 P12 / P12-13 写法。
"""
from __future__ import annotations

from typing import Any

SIM_TAG: str = "本地复现用模拟数据"

# 每份文档：file_name / doc_type / part_no / doc_version / pages
# pages 为 [(页码标识, 该页正文文本), ...]，一条 page 切成一块 chunk
DOCUMENTS: list[dict[str, Any]] = [
    {
        "file_name": "WI-DEMO-PART-001-A.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "DEMO-PART-001",
        "doc_version": "A",
        "pages": [
            ("P12",
             f"{SIM_TAG}｜作业指导书 WI-DEMO-PART-001-A 版本 A。本页规定制动钳体 DEMO-PART-001 的装配作业："
             "工序 OP10 上料、工序 OP20 压装密封圈 DEMO-PART-001-01，作业员须核对零件号与版本，"
             "按作业指导书逐项点检并记录，依据页码 P12 可回链。"),
            ("P12-13",
             f"{SIM_TAG}｜接上页：导向销 DEMO-PART-001-02 拧紧扭矩 35 N·m，刹车片 DEMO-PART-001-03 装配后"
             "需用工位检具复测。变更时须同步换版作业指导书与工序卡，依据页码 P12-13 可回链。"),
        ],
    },
    {
        "file_name": "WI-DEMO-PART-001-B.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "DEMO-PART-001",
        "doc_version": "B",
        "pages": [
            ("P12",
             f"{SIM_TAG}｜作业指导书 WI-DEMO-PART-001-B 版本 B（同零件号 DEMO-PART-001 的新版本，边界样本①）。"
             "相较版本 A 调整了密封圈压装顺序与扭矩上限，旧版 A 仍可能被检索命中，核对影响范围时须"
             "以版本 B 为准；本页为 P12。"),
        ],
    },
    {
        "file_name": "WI-DEMO-PART-002-B.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "DEMO-PART-002",
        "doc_version": "B",
        "pages": [
            ("P8",
             f"{SIM_TAG}｜安全件作业指导书 WI-DEMO-PART-002-B 版本 B。零件 DEMO-PART-002 为安全件，"
             "制动软管支架焊接工序 OP70 必须由质量部本人会签后方可换版；作业员按作业指导书记录焊点"
             "编号与检具读数，依据页码 P8。"),
        ],
    },
    {
        "file_name": "SOP-GENERAL-ASSEMBLY.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "DEMO-PART-001",
        "doc_version": "A",
        "pages": [
            ("P5",
             f"{SIM_TAG}｜总装通用作业指导书（边界样本②：文件名未含零件号）。正文文本层明确引用零件 "
             "DEMO-PART-001 与 DEMO-PART-002：凡涉及制动钳体 DEMO-PART-001 的装配工位，须对照本通用"
             "作业指导书 P5 的点检表执行，文件名对不上时以正文零件号为准。"),
        ],
    },
    {
        "file_name": "PC-DEMO-PART-001-A.pdf",
        "doc_type": "PROCESS_CARD",
        "part_no": "DEMO-PART-001",
        "doc_version": "A",
        "pages": [
            ("P3",
             f"{SIM_TAG}｜工序卡 PC-DEMO-PART-001-A：零件 DEMO-PART-001 版本 A，工序 OP20 密封圈压装，"
             "设备编号 PRESS-07，节拍 42 秒，工序卡与作业指导书 WI-DEMO-PART-001-A 配套使用。"),
            ("P4",
             f"{SIM_TAG}｜工序卡续页：OP30 导向销拧紧、OP40 总成气密测试；关键参数变更时须登记工艺"
             "更改说明并换版工序卡，依据页码 P4。"),
        ],
    },
    {
        "file_name": "PC-OP70-WELDING.pdf",
        "doc_type": "PROCESS_CARD",
        "part_no": "DEMO-PART-002",
        "doc_version": "B",
        "pages": [
            ("P2",
             f"{SIM_TAG}｜焊接工序卡（边界样本：卡面仅标工序号 OP70，未直接标零件号）。该工序实际加工 "
             "DEMO-PART-002 安全件支架，关联作业指导书 WI-DEMO-PART-002-B；多零件共用本卡，核对影响"
             "范围时须按正文补列，依据页码 P2。"),
        ],
    },
    {
        "file_name": "GL-DEMO-PART-001-A.pdf",
        "doc_type": "GAUGE_LIST",
        "part_no": "DEMO-PART-001",
        "doc_version": "A",
        "pages": [
            ("P1",
             f"{SIM_TAG}｜检具清单 GL-DEMO-PART-001-A：零件 DEMO-PART-001 专用检具含气密检具 G-101、"
             "扭矩扳手 G-205、密封圈压装深度规 G-330；检具须按版本 A 校准，依据页码 P1。"),
            ("P2",
             f"{SIM_TAG}｜检具清单续页：版本换版到 B 时，扭矩扳手设定值同步更新，检具清单与工序卡一并"
             "复核，避免漏列检具项，依据页码 P2。"),
        ],
    },
    {
        "file_name": "GL-COMMON-GAUGE.pdf",
        "doc_type": "GAUGE_LIST",
        "part_no": "DEMO-PART-001",
        "doc_version": "A",
        "pages": [
            ("P6",
             f"{SIM_TAG}｜通用检具清单（边界样本：多零件共用）。通规 T-001 同时用于 DEMO-PART-001、"
             "DEMO-PART-002、DEMO-PART-003 的尺寸抽检；清单本身不标注单一零件号，靠正文关联，属易漏列"
             "的检具清单边界样本，依据页码 P6。"),
        ],
    },
    {
        "file_name": "CN-DEMO-PART-001-A2B.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "DEMO-PART-001",
        "doc_version": "B",
        "pages": [
            ("P1",
             f"{SIM_TAG}｜工艺更改说明（ECN 换版 A→B）：零件 DEMO-PART-001 密封圈材质调整，作业指导书"
             "由 A 版换为 B 版，工序卡 OP20 压装顺序同步更改；本次变更影响 BOM 节点、作业指导书、"
             "工序卡与检具清单，依据页码 P1。"),
            ("P2",
             f"{SIM_TAG}｜工艺更改说明续页（边界样本③）：替代料 DEMO-PART-001-01R 在 PLM 导出快照中"
             "未标注替代关系，靠人工映射补列；换版后须重新核对影响清单并提交会签，依据页码 P2。"),
        ],
    },
    {
        "file_name": "CN-DEMO-PART-002-SAFETY.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "DEMO-PART-002",
        "doc_version": "B",
        "pages": [
            ("P1",
             f"{SIM_TAG}｜安全件工艺更改说明：零件 DEMO-PART-002 支架材料升级，涉及安全件，质量部本人"
             "会签前不得登记台账；作业指导书 WI-DEMO-PART-002-B 与工序卡 OP70 须同步换版，依据页码 P1。"),
        ],
    },
    {
        "file_name": "WI-DEMO-PART-003-A.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "DEMO-PART-003",
        "doc_version": "A",
        "pages": [
            ("P7",
             f"{SIM_TAG}｜作业指导书 WI-DEMO-PART-003-A 版本 A：零件 DEMO-PART-003 卡钳装饰罩装配，"
             "工序 OP15 卡扣压合；该 ECN 曾发生会签驳回，退回工艺员重算影响清单，依据页码 P7。"),
        ],
    },
]

# 只读 PLM BOM 导出快照位于同目录 bom_snapshot.csv；本模块不写该 CSV，保持只读无写路径。
BOM_SNAPSHOT_NOTE: str = "只读 PLM 导出快照见同目录 bom_snapshot.csv（本地复现用模拟数据）"
