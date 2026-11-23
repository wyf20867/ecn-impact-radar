# mcp_server — D3：独立 MCP server + RAG

## 1　定位与范围

D3 交付：Chroma 入库与分块、RAG 检索带出处、用 mcp SDK 写独立 MCP server、
5 个工具可独立调用并返回「文件 + 页码」。**5 个智能体编排属于 D4，本阶段不做**，
这里只交付可被智能体调用的工具与自检。

## 2　目录

```
mcp_server/
  server.py        # 5 个工具真实逻辑 + @mcp.tool() 薄封装 + stdio 启动点
  embeddings.py    # 离线确定性向量（字符 bigram 哈希 + L2 归一化）
  ingest.py        # 固定语料按页切块，幂等写入 doc_index 与 Chroma
  selftest.py      # 不依赖 MCP client 的直调自检
  config.py        # 连接串、路径、返回码、角色口径等公共配置
  corpus/
    docs_data.py      # 11 份固定模拟工艺文档（作业指导书/工序卡/检具清单/工艺更改说明）
    bom_snapshot.csv  # 只读 PLM BOM 导出快照（本地复现用模拟数据）
  README.md
data/chroma/       # 运行期向量产物，已被 .gitignore 忽略
```

## 3　启动方式

```bash
uv run python mcp_server/server.py
```

stdio transport，由 MCP client（D4 用 LangChain 的 MCP adapters）按需拉起；
进程不监听端口、不常驻、不对外发数据。仅 `import mcp_server.server` 时只会注册
工具，不会启动服务（`mcp.run()` 放在主入口守卫里）。

## 4　环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DB_URL` | `mysql+pymysql://root:root@127.0.0.1:3306/ecn_radar?charset=utf8mb4` | 业务库连接串；运行期只读写 6 张业务表的数据 |

Chroma 持久化目录固定为项目根下的 `data/chroma/`，由代码按文件位置推导，无需配置。

## 5　五个 tools：入参 / 出参

工具统一返回 `{code, msg, data}`，`code` 对齐 `backend/app/constants.py` 的 `Code`。

| tool | 读 / 写 | 入参 | `data` 关键字段 |
| --- | --- | --- | --- |
| `bom_neighborhood_query` | 只读 | `part_no, version, depth` | `candidates[]`、`candidate_count`、`plm_snapshot`、`recall_policy`；候选每项含 `object_type / object_ref / evidence_file / evidence_page / evidence_bom_row / evidence_ready / is_alternate / layer / reason` |
| `doc_search` | RAG 只读 | `query, part_no, top_k` | `hits[]`、`top_k`、`returned`；命中每项含 `file_name / page / excerpt / score / part_no / doc_version / chunk_id` |
| `impact_item_write` | 写 | `ecn_id, items[]` | `inserted[]`、`skipped[]`、`rejected[]`、`batch_rejected`、`status`；`items` 每项含 `object_type / object_ref / evidence_file / evidence_page`，可选 `evidence_bom_row / source / updated_by` |
| `signoff_submit` | 写 | `ecn_id, role, approver, opinion, action` | `id / ecn_id / role / approver / status / safety_flag / append_only`；`action` 取 `确认` / `驳回`（亦接受 approve / reject） |
| `change_log_write` | 写 | `ecn_id, action, from_version, to_version, operator` | `id / action / from_version / to_version / operator / baseline_event / status_note` |

说明：5 个普通 Python 函数各多一个可选 `conn` 参数，供 `selftest.py` 注入事务并
回滚；`@mcp.tool()` 薄封装不暴露该参数，MCP 侧入参严格为上表所列。
`signoff_submit` 工具层只拦代签 / 假签（签字人真实、角色匹配、管理员不得代签），
安全件不排他拒绝其它角色；是否有质量部本人的有效批准由状态机层进入台账前判定。

## 6　离线 embedding 的设计取舍

- **不使用 Chroma 内置 embedding function**：创建集合时显式传入 `None` 禁用；
  所有向量由 `embeddings.py` 自己算好后，显式传给 `add(embeddings=...)` 与
  `query(query_embeddings=...)`，因此不会触发任何权重下载。
- **不依赖模型**：不联网、不下载，不用 sentence-transformers / ONNX / 任何预训练模型。
- **切分方式**：中文逐字切、相邻两字组 bigram（中文匹配主力）；ASCII 连续词
  （零件号、版本号、工序号，允许内嵌连字符等）整体保留为 unigram，并与相邻
  token 再组 bigram，保证中文查询与中文语料按字面重叠匹配。
- **向量化**：`sha256` 确定性哈希映射到固定 256 维、按符号累加、最后 L2 归一化；
  跨进程、跨平台结果一致。
- **取舍**：语义泛化弱于预训练模型，但满足工厂内网离线、结果可复现、中文按字面
  可匹配三项硬约束；本项目是方法论复现环境，不追求语义检索的 SOTA 指标。

## 7　红线约束清单（代码级保证）

1. **不自动发布变更到车间**：本目录无任何定时、后台或循环触发点；台账工具只登记
   一行记录，不改动 ECN 状态，也不触碰发布相关字段，发布始终由人触发。
2. **不改写 PLM 里的 BOM**：BOM 导出快照以只读方式打开，工具与入库脚本都没有
   写回该快照的路径；邻域查询只读加载并建索引。
3. **安全件必须质量部人工签（进入 logged 的必要条件，非排他条件）**：登记台账 /
   进入 `logged` 前必须有质量部本人的有效批准，由 `backend/app/rules.py` 的
   `assert_quality_sign_for_logged` 在状态机层校验。会签工具层只保证签字人在用户表
   真实存在、角色与入参匹配、管理员不得代签（拦代签 / 假签），**不得**因安全件而
   排他式拒绝工艺 / 采购 / 车间等非质量角色会签；那种「安全件只允许质量角色会签」
   的排他实现会让四方永远无法齐签、安全件业务链死锁，是错误实现。
4. **漏列不可接受、误列可接受**：BOM 邻域工具阈值往「多列」偏——双向邻域、
   版本不硬过滤、历史同类 ECN 全状态列出、BOM 节点与作业指导书兜底补列；
   人工确认点放在提交会签之前，影响项工具只产出 `draft`。
5. **依据出处唯一口径**：文件名 + 页码均非空才算有效依据，BOM 行号仅作补充定位；
   无依据的影响项整批拒绝；检索结果中缺文件或缺页码的条目不返回，并用
   `chunk_id` 回链 `doc_index` 元数据索引。
6. **会签 append-only**：每次确认或驳回都新增一行，不覆盖已有会签记录。
7. **不改表结构**：只做业务数据读写与元数据入库，不执行任何表结构变更。

## 8　运行命令

```bash
uv run python mcp_server/ingest.py     # 幂等入库（建议先跑一次）
uv run python mcp_server/selftest.py   # 直调自检：真实 MySQL，写操作事务回滚
uv run python mcp_server/server.py     # stdio 启动 MCP server（由 client 拉起）
```

`ingest.py` 幂等：`doc_index` 侧按 `chunk_id` 去重后只插入缺失行，Chroma 侧按同一
`chunk_id` 覆盖写；重复运行不重复插入。`selftest.py` 先幂等准备语料，再在单个事务
内造明确标注「本地复现用模拟数据」的演示用户 / 演示 ECN，结束时统一回滚，
结尾打印 `PASS x / FAIL y`，任一失败退出码非 0。

## 9　与 D4 五个智能体的对应关系

| 智能体 | 用哪个工具 | 落点 |
| --- | --- | --- |
| A1 ECN 要点解析 | `impact_item_write`（前置校验） | `ecn.*` 新增、影响项前置校验 |
| A2 BOM 邻域查询 | `bom_neighborhood_query` | 候选影响项（draft） |
| A3 指导书 / 工序卡检索 | `doc_search` | `impact_item.evidence_*` |
| A4 影响清单合并 | `impact_item_write` | 增删改 + 提交会签前人工确认 |
| A5 会签与台账 | `signoff_submit` + `change_log_write` | `signoff.*`、`change_log.*` |

> D3 只交工具与自检；A1–A5 的编排、流程图、状态机与人工确认点在 D4 完成。

## 10　数据与口径一致性

- 11 份语料与 BOM 快照全部标注「本地复现用模拟数据」，零件号沿用
  `backend/seed.py` 的 `DEMO-PART-00x` 演示设定；刻意复现数据卡三类边界样本：
  同零件号两个版本的指导书、文件名对不上但正文含零件号、替代料未标靠映射补列。
- 依据出处口径与 `backend/app/rules.py` 一致；角色、状态码与
  `backend/app/constants.py` 一致；`doc_index` 字段与 `.workbuddy/specs/db_schema.sql` 一致。
- `action=提交会签` 的台账记录用作编制时长基线事件（取该单最早一条的登记时间，
  对应 `.workbuddy/specs/db_schema.md` 第 6 节），本阶段只负责写入，不消费该基线。
