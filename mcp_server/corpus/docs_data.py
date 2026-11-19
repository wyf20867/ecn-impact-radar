# -*- coding: utf-8 -*-
"""工艺文档语料（本地复现环境构造，非甲方真实文件）。

覆盖 5 个零件体系、4 类文档（作业指导书 / 工序卡 / 检具清单 / 工艺更改说明），
正文按真实工艺文件写法组织（工序号、设备编号、扭矩/公差/检具编号、点检项），
不再在每页重复「模拟数据」字样——该标识由接口层 simulated 字段统一给出。

刻意保留三类边界样本（评测用）：
  ① 同零件号两版本的作业指导书（WI-...-A 与 WI-...-B）；
  ② 文件名与零件号对不上、但正文含零件号（SOP-GENERAL-ASSEMBLY）；
  ③ 替代料未在文件名标出、只在正文出现（配合 bom_snapshot.csv 的 ...-01R 行）。

file_name 是「依据出处」的元数据标识（本地不落真实 PDF），原文以内联文本提供。
page 支持 P12 / P12-13 写法；一条 page 切成一块 chunk。
"""
from __future__ import annotations

from typing import Any

# 每份文档：file_name / doc_type / part_no / doc_version / pages
DOCUMENTS: list[dict[str, Any]] = [
    # ========== B1-CAL-4821 制动钳总成 ==========
    {
        "file_name": "WI-B1-CAL-4821-A.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-CAL-4821",
        "doc_version": "A",
        "pages": [
            ("P12",
             "作业指导书 WI-B1-CAL-4821-A（版本 A）｜制动钳体装配。"
             "工序 OP10 上料：核对零件号 B1-CAL-4821 与版本标识，检查来料批次卡与防错销位置；"
             "工序 OP20 密封圈压装：取密封圈 B1-CAL-4821-01 装入沟槽，压装设备 PRESS-07，压装力 8±0.5kN，"
             "压装后目视确认无翻边、无切边。作业员逐项点检并记录于随工卡。"),
            ("P12-13",
             "作业指导书 WI-B1-CAL-4821-A 续页｜工序 OP30 导向销拧紧：导向销 B1-CAL-4821-02 拧紧扭矩 35 N·m，"
             "采用扭矩扳手 G-205，拧紧顺序对角交叉两遍；工序 OP40 刹车片装配：刹车片 B1-CAL-4821-03 共 4 片，"
             "装配后用工位检具复测间隙 0.15~0.35mm。任何参数变更须同步换版本作业指导书与工序卡。"),
            ("P14",
             "作业指导书 WI-B1-CAL-4821-A 续页｜工序 OP50 总成气密测试：测试压力 0.6MPa，保压 30 秒，"
             "压降不超过 0.02MPa 为合格；不合格品隔离至红箱并挂标识。"
             "关键特性（CC）项须 100% 记录，记录保存期 3 年。"),
        ],
    },
    {
        "file_name": "WI-B1-CAL-4821-B.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-CAL-4821",
        "doc_version": "B",
        "pages": [
            ("P12",
             "作业指导书 WI-B1-CAL-4821-B（版本 B，替代版本 A）｜本版依据 ECN 变更调整密封圈压装顺序与扭矩上限。"
             "工序 OP20 改为先压装后涂脂，压装力上限由 8.5kN 降至 8.0kN；"
             "工序 OP30 导向销拧紧扭矩上限由 38 N·m 调整为 35 N·m。"
             "旧版 A 作废，现场只允许使用版本 B；核对影响范围时以本版为准。"),
            ("P13",
             "作业指导书 WI-B1-CAL-4821-B 续页｜新增工序 OP25 密封圈回弹检测："
             "压装后静置 60 秒，回弹量 ≤0.3mm 为合格，检测数据录入 MES。"
             "本页同时规定版本切换时首件必须三坐标复测并留存报告。"),
        ],
    },
    {
        "file_name": "PC-B1-CAL-4821-A.pdf",
        "doc_type": "PROCESS_CARD",
        "part_no": "B1-CAL-4821",
        "doc_version": "A",
        "pages": [
            ("P3",
             "工序卡 PC-B1-CAL-4821-A｜零件 B1-CAL-4821 版本 A。工序 OP20 密封圈压装："
             "设备编号 PRESS-07，节拍 42 秒，工装夹具 FIX-CAL-20，操作要点见作业指导书 WI-B1-CAL-4821-A。"
             "工序卡与作业指导书配套使用，缺一不得开工。"),
            ("P4",
             "工序卡 PC-B1-CAL-4821-A 续页｜工序 OP30 导向销拧紧（扭矩 35 N·m，检具 G-205）、"
             "工序 OP40 总成气密测试（0.6MPa/30s）；关键工序变更须登记工艺更改说明并换版本工序卡。"),
        ],
    },
    {
        "file_name": "GL-B1-CAL-4821-A.pdf",
        "doc_type": "GAUGE_LIST",
        "part_no": "B1-CAL-4821",
        "doc_version": "A",
        "pages": [
            ("P1",
             "检具清单 GL-B1-CAL-4821-A｜零件 B1-CAL-4821 专用检具：气密检具 G-101（校准周期 6 个月）、"
             "扭矩扳手 G-205（量程 5~50 N·m，精度 ±3%）、密封圈压装深度规 G-330。"
             "检具须按版本 A 校准并在有效期内使用。"),
            ("P2",
             "检具清单 GL-B1-CAL-4821-A 续页｜版本由 A 换版至 B 时，扭矩扳手 G-205 设定值同步由 38 N·m "
             "更新为 35 N·m；检具清单须与工序卡一并复核，避免漏列检具项。"),
        ],
    },
    {
        "file_name": "CN-B1-CAL-4821-A2B.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "B1-CAL-4821",
        "doc_version": "B",
        "pages": [
            ("P1",
             "工艺更改说明 CN-B1-CAL-4821-A2B｜零件 B1-CAL-4821 密封圈材质由丁腈橡胶改为氟橡胶。"
             "本次变更影响：BOM 节点（密封圈本体及替代料）、作业指导书（A 版换 B 版）、"
             "工序卡 OP20 压装顺序、检具清单扭矩设定值。以上四类须同步换版并重新会签。"),
            ("P2",
             "工艺更改说明 CN-B1-CAL-4821-A2B 续页｜替代料 B1-CAL-4821-01R 在 PLM 导出快照中未标注替代关系，"
             "需由工艺员按人工映射表补列；换版后须重新核对影响清单并提交会签，"
             "漏列替代料将导致车间按旧料生产。"),
        ],
    },
    # ========== B1-DSK-2350 制动盘（安全件）==========
    {
        "file_name": "WI-B1-DSK-2350-B.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-DSK-2350",
        "doc_version": "B",
        "pages": [
            ("P8",
             "作业指导书 WI-B1-DSK-2350-B（版本 B）｜安全件。零件 B1-DSK-2350 制动盘支架总成，"
             "焊接工序 OP70：焊接电流 180±5A、氩气流量 12L/min、焊后自然冷却不低于 10 分钟。"
             "焊点编号 1~8 须逐一记录，检具读数留存。本件为安全件，质量部本人会签后方可换版。"),
            ("P9",
             "作业指导书 WI-B1-DSK-2350-B 续页｜焊后工序 OP80 摩擦面磨削："
             "表面粗糙度 Ra 1.2~1.6，平面度 ≤0.05mm；磨削后做探伤，裂纹判废。"
             "安全件关键特性全部 100% 检验，检验记录随件流转。"),
        ],
    },
    {
        "file_name": "PC-OP70-WELDING.pdf",
        "doc_type": "PROCESS_CARD",
        "part_no": "B1-DSK-2350",
        "doc_version": "B",
        "pages": [
            ("P2",
             "焊接工序卡 OP70｜卡面标工序号 OP70（多零件共用本卡，卡面未直接标零件号）。"
             "本工序实际加工 B1-DSK-2350 安全件支架，配作业指导书 WI-B1-DSK-2350-B；"
             "设备 WELD-03，焊机型号 NBC-350，节拍 96 秒。核对影响范围时须按正文补列本卡。"),
        ],
    },
    {
        "file_name": "GL-B1-DSK-2350-B.pdf",
        "doc_type": "GAUGE_LIST",
        "part_no": "B1-DSK-2350",
        "doc_version": "B",
        "pages": [
            ("P4",
             "检具清单 GL-B1-DSK-2350-B｜安全件专用检具：平面度检具 G-410、"
             "粗糙度仪 G-415（Ra 0.05~10，校准周期 3 个月）、探伤剂批次记录表。"
             "安全件检具校准周期缩短为 3 个月，超期不得使用。"),
        ],
    },
    {
        "file_name": "CN-B1-DSK-2350-SAFETY.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "B1-DSK-2350",
        "doc_version": "B",
        "pages": [
            ("P1",
             "安全件工艺更改说明 CN-B1-DSK-2350-SAFETY｜零件 B1-DSK-2350 支架材料由 Q235 升级为 Q345，"
             "涉及安全件。变更影响：BOM 节点、作业指导书 WI-B1-DSK-2350-B、工序卡 OP70 焊接参数、检具清单。"
             "质量部本人会签前不得登记台账，系统不得代签。"),
        ],
    },
    # ========== B1-CAP-4821 卡钳装饰罩 ==========
    {
        "file_name": "WI-B1-CAP-4821-A.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-CAP-4821",
        "doc_version": "A",
        "pages": [
            ("P7",
             "作业指导书 WI-B1-CAP-4821-A（版本 A）｜装饰罩装配。工序 OP15 卡扣压合："
             "卡扣 B1-CAP-4821-01 共 4 处，压合力 120±10N，压合后目视确认卡扣根部无白化发白。"
             "路试振动工况下曾出现卡扣松脱，本版已加厚卡扣根部至 2.2mm 并增加防脱倒钩。"),
            ("P8",
             "作业指导书 WI-B1-CAP-4821-A 续页｜工序 OP16 色差目检：在 D65 标准光源下比对色板，"
             "ΔE ≤1.0 为合格；超出时隔离并通知注塑工序调整色母配比。"),
        ],
    },
    {
        "file_name": "PC-B1-CAP-4821-A.pdf",
        "doc_type": "PROCESS_CARD",
        "part_no": "B1-CAP-4821",
        "doc_version": "A",
        "pages": [
            ("P2",
             "工序卡 PC-B1-CAP-4821-A｜零件 B1-CAP-4821 版本 A。工序 OP15 卡扣压合："
             "设备 ASSY-12，压头型号 PH-12B，节拍 28 秒；工序 OP16 色差目检配标准光源箱 LIGHT-D65。"
             "卡扣结构或压合力调整须换版本工序卡。"),
        ],
    },
    # ========== B1-PMP-3300 制动主缸 ==========
    {
        "file_name": "WI-B1-PMP-3300-A.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-PMP-3300",
        "doc_version": "A",
        "pages": [
            ("P5",
             "作业指导书 WI-B1-PMP-3300-A（版本 A）｜制动主缸装配。工序 OP10 主缸活塞装入："
             "活塞 B1-PMP-3300-01 涂专用制动液润滑后装入缸筒，装配力 ≤150N，禁止敲击；"
             "工序 OP20 密封皮碗安装：皮碗 B1-PMP-3300-03 方向不得装反，唇口朝向压力侧。"),
            ("P6",
             "作业指导书 WI-B1-PMP-3300-A 续页｜工序 OP30 储液罐压装：储液罐 B1-PMP-3300-02 压装后"
             "横拉 50N 保持 3 秒不脱出；工序 OP40 密封性测试：0.8MPa 保压 60 秒，压降 ≤0.03MPa。"
             "制动主缸属安全相关件，测试记录须完整留存。"),
        ],
    },
    {
        "file_name": "PC-B1-PMP-3300-A.pdf",
        "doc_type": "PROCESS_CARD",
        "part_no": "B1-PMP-3300",
        "doc_version": "A",
        "pages": [
            ("P3",
             "工序卡 PC-B1-PMP-3300-A｜零件 B1-PMP-3300 版本 A。工序 OP10/OP20 装配："
             "设备 ASSY-21，防错装置检查皮碗方向；工序 OP40 密封测试台 LEAK-05，节拍 130 秒。"),
        ],
    },
    {
        "file_name": "GL-B1-PMP-3300-A.pdf",
        "doc_type": "GAUGE_LIST",
        "part_no": "B1-PMP-3300",
        "doc_version": "A",
        "pages": [
            ("P2",
             "检具清单 GL-B1-PMP-3300-A｜零件 B1-PMP-3300 专用检具：压力表 G-520（0~2.5MPa，0.4 级）、"
             "密封测试接头 G-525、皮碗方向检具 G-530。压力表校准周期 6 个月。"),
        ],
    },
    {
        "file_name": "CN-B1-PMP-3300-A2B.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "B1-PMP-3300",
        "doc_version": "B",
        "pages": [
            ("P1",
             "工艺更改说明 CN-B1-PMP-3300-A2B｜零件 B1-PMP-3300 密封皮碗材质由 EPDM 改为氢化丁腈（HNBR），"
             "提升耐制动液性能。变更影响：BOM 节点（皮碗）、作业指导书 A 版换 B 版、"
             "工序卡 OP20 装配力上限由 150N 调整为 130N、检具清单增加皮碗硬度检测项。"),
        ],
    },
    # ========== B1-HUB-6600 轮毂轴承单元 ==========
    {
        "file_name": "WI-B1-HUB-6600-A.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-HUB-6600",
        "doc_version": "A",
        "pages": [
            ("P4",
             "作业指导书 WI-B1-HUB-6600-A（版本 A）｜轮毂轴承单元装配。工序 OP05 内圈压装："
             "轴承内圈 B1-HUB-6600-01 压装力 25±2kN；工序 OP06 外圈压装：外圈 B1-HUB-6600-02 压装后"
             "端面跳动 ≤0.02mm；工序 OP07 磁性编码器安装：编码器 B1-HUB-6600-03 贴合间隙 0.3~0.8mm。"),
            ("P5",
             "作业指导书 WI-B1-HUB-6600-A 续页｜工序 OP08 游隙调整与注脂：轴向游隙 0.02~0.06mm，"
             "注脂量 4.5±0.3g；工序 OP09 ABS 信号测试：转速模拟 100rpm，信号波形无丢帧。"
             "轴承属行走安全件，游隙超差整批隔离。"),
        ],
    },
    {
        "file_name": "WI-B1-HUB-6600-B.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-HUB-6600",
        "doc_version": "B",
        "pages": [
            ("P4",
             "作业指导书 WI-B1-HUB-6600-B（版本 B，替代版本 A）｜本版依据 ECN 将磁性编码器由"
             "磁阻式改为霍尔式，安装间隙由 0.3~0.8mm 调整为 0.5~1.0mm，"
             "OP09 信号测试频率上限由 100rpm 提升至 200rpm。旧版 A 作废。"),
        ],
    },
    {
        "file_name": "PC-B1-HUB-6600-A.pdf",
        "doc_type": "PROCESS_CARD",
        "part_no": "B1-HUB-6600",
        "doc_version": "A",
        "pages": [
            ("P1",
             "工序卡 PC-B1-HUB-6600-A｜零件 B1-HUB-6600 版本 A。工序 OP05~OP07 压装："
             "压装机 PRESS-31，压力传感器每班校准；工序 OP09 ABS 测试台 ABS-02，节拍 45 秒。"),
        ],
    },
    {
        "file_name": "GL-B1-HUB-6600-A.pdf",
        "doc_type": "GAUGE_LIST",
        "part_no": "B1-HUB-6600",
        "doc_version": "A",
        "pages": [
            ("P1",
             "检具清单 GL-B1-HUB-6600-A｜零件 B1-HUB-6600 专用检具：游隙测量仪 G-610、"
             "端面跳动检具 G-615、注脂量天平 G-620（精度 0.01g）。"),
        ],
    },
    # ========== 边界样本 ==========
    {
        "file_name": "SOP-GENERAL-ASSEMBLY.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-CAL-4821",
        "doc_version": "A",
        "pages": [
            ("P5",
             "总装通用作业指导书 SOP-GENERAL-ASSEMBLY（文件名未含零件号）。"
             "正文明确引用：凡涉及制动钳体 B1-CAL-4821、制动盘总成 B1-DSK-2350 的装配工位，"
             "须对照本通用指导书 P5 的通用点检表执行——紧固件扭矩复核、防错销确认、首件三检。"
             "文件名与零件号对不上时以正文引用为准。"),
            ("P6",
             "总装通用作业指导书 SOP-GENERAL-ASSEMBLY 续页｜通用要求："
             "所有安全相关件（制动钳体、制动盘、主缸、轮毂轴承）装配后须做功能测试并记录；"
             "变更涉及本指导书引用零件时，须同步复核本文件是否需要换版。"),
        ],
    },
    {
        "file_name": "GL-COMMON-GAUGE.pdf",
        "doc_type": "GAUGE_LIST",
        "part_no": "B1-CAL-4821",
        "doc_version": "A",
        "pages": [
            ("P6",
             "通用检具清单 GL-COMMON-GAUGE（多零件共用，清单本身不标单一零件号）。"
             "通规 T-001 同时用于 B1-CAL-4821、B1-DSK-2350、B1-CAP-4821 的尺寸抽检；"
             "卡尺 C-100 用于 B1-PMP-3300、B1-HUB-6600 的抽检。"
             "多零件共用检具在变更核对的易漏列，须按正文关联补列。"),
        ],
    },
    {
        "file_name": "GL-COMMON-FIXTURE.pdf",
        "doc_type": "GAUGE_LIST",
        "part_no": "B1-CAL-4821",
        "doc_version": "A",
        "pages": [
            ("P3",
             "通用工装夹具清单 GL-COMMON-FIXTURE（多零件共用）。"
             "夹具 FIX-CAL-20 用于 B1-CAL-4821 压装工位；夹具 FIX-PMP-10 用于 B1-PMP-3300 装配工位；"
             "夹具需随零件换版复核定位销与限位块是否仍适用。"),
        ],
    },
    {
        "file_name": "QC-INCOMING-INSPECTION.pdf",
        "doc_type": "WORK_INSTRUCTION",
        "part_no": "B1-CAL-4821",
        "doc_version": "A",
        "pages": [
            ("P2",
             "来料检验规范 QC-INCOMING-INSPECTION（覆盖总成 B1-ASM-9000 及其全部子件）。"
             "检验项目：外观（无毛刺/无油污）、关键尺寸（按图纸公差）、材质证明（随批提供）。"
             "安全相关子件（B1-DSK-2350、B1-PMP-3300、B1-HUB-6600）加做材质光谱分析。"),
        ],
    },
    {
        "file_name": "PFMEA-ASM-9000.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "B1-ASM-9000",
        "doc_version": "B",
        "pages": [
            ("P3",
             "过程失效模式分析 PFMEA-ASM-9000（总成 B1-ASM-9000，版本 B）。"
             "高风险项 RPN>100：制动钳体密封圈压装不到位（S=9）、制动盘摩擦面粗糙度超差（S=8）、"
             "轮毂轴承游隙超差（S=8）。子件变更时须复核对应失效模式与控制措施是否需要更新。"),
        ],
    },
    {
        "file_name": "REAL-NHTSA-ODI-Engineering-Analysis.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "B1-CAL-4821",
        "doc_version": "N/A",
        "source_url": "https://static.nhtsa.gov/odi/inv/2015/INOA-EA15001-4970.PDF",
        "pages": [
            ("P1",
             "公开行业质量案例（非本零件）：NHTSA ODI Engineering Analysis EA 15-001，"
             "Air Bag Inflator Rupture。Investigation opened 02/24/2015，subject air bag inflator rupture。"
             "Manufacturer and product information: Takata Corporation and multiple OEMs; various MY 2001-2011 models;"
             "population 11,500,000 estimated. Problem description: inflator(s) may rupture during frontal air bag deployment,"
             "resulting in metal fragments being propelled into the passenger compartment."),
            ("P2",
             "公开行业质量案例（非本零件）：ODI requested additional recalls after field events outside high absolute humidity regions."
             "The investigation focuses on root cause analysis, other potential defect consequences, identification of affected vehicles scope,"
             "and adequacy of the remedy. 关键词：安全件 / 缺陷 / 召回 / 根因分析 / 供应商质量 / 影响范围核对。"),
        ],
    },
    {
        "file_name": "REAL-GPO-Takata-Consent-Order.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "B1-CAL-4821",
        "doc_version": "N/A",
        "source_url": "https://www.gpo.gov/fdsys/pkg/FR-2016-12-27/pdf/2016-31065.pdf",
        "pages": [
            ("P1",
             "公开行业质量案例（非本零件）：Federal Register / Vol. 81, No. 248 / December 27, 2016。"
             "NHTSA consent order and coordinated remedy program for Takata air bag inflators."
             "The order covers expansion vehicle manufacturers and affected manufacturers, remedy parts supply,"
             "and phased recall scheduling. 关键词：法规 / 变更控制 / 供应商 / 召回 /  remedial parts / 供应链。"),
            ("P2",
             "公开行业质量案例（非本零件）：NHTSA reported ballistic testing on inflators returned from the field,"
             "and root cause findings applicable to most non-desiccated PSAN frontal inflators."
             "The likely root cause is a function of time, temperature cycling, and environmental moisture."
             "Developing and validating new remedy parts can add several months. 关键词：根因 / 环境试验 / 验证 / 换版。"),
        ],
    },
    {
        "file_name": "REAL-NHTSA-OrbitalATK-RootCause.pdf",
        "doc_type": "CHANGE_NOTE",
        "part_no": "B1-CAL-4821",
        "doc_version": "N/A",
        "source_url": "https://business.cch.com/plsd/Orbital_ATK_Research_Summary.pdf",
        "pages": [
            ("P1",
             "公开行业质量案例（非本零件）：Takata Inflator Rupture Root Cause Summary Report，"
             "submitted to NHTSA by Orbital ATK for the Independent Testing Coalition，September 2016。"),
            ("P5",
             "公开行业质量案例（非本零件）：Executive Summary。Orbital ATK independent investigation identified three factors:"
             "pressed phase-stabilized ammonium nitrate propellant without moisture-absorbing desiccant;"
             "long-term exposure to repeated high-temperature cycling in the presence of moisture;"
             "inflator assembly that does not adequately prevent moisture intrusion under high humidity."
             "The investigation covered NHTSA recalls 15E-040 to 15E-043, approximately 23 million inflators."
             "关键词：根因分析 / 失效模式 / 湿度 / 温度循环 / 设计变更 / 会签追溯。"),
        ],
    },
]

# 只读 PLM BOM 导出快照位于同目录 bom_snapshot.csv；本模块不写该 CSV，保持只读无写路径。
BOM_SNAPSHOT_NOTE: str = "只读 PLM 导出快照见同目录 bom_snapshot.csv"
