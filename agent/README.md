# D3｜LangChain MCP 客户端

本目录只放 D3 的「客户端」部分：`mcp_client.py` 用 **LangChain 的 MCP 适配器**
（`langchain-mcp-adapters`）以 stdio 拉起项目根 `mcp_server/server.py`，把 5 个 MCP tools
转成 LangChain 标准 `BaseTool`，并做一次可复现的调用验证。

## 运行

```bash
uv run python agent/mcp_client.py
```

预期输出 `PASS 5 / FAIL 0`，退出码 0；不依赖任何模型 API Key。

## 连接方式

- `client = MultiServerMCPClient(...)` → `async with client.session("ecn_radar")` →
  `tools = await load_mcp_tools(session)`。
- 新版适配器（0.1.0 起）**不允许**把 `MultiServerMCPClient` 本身当上下文管理器；
  首版实现曾在此报 `NotImplementedError`，已按官方用法改为 `session()`。
- 用 `.venv/Scripts/python.exe` 绝对路径拉起 server，避免包管理器的提示信息写进
  stdout 破坏 stdio 上的 JSON-RPC 帧；`cwd` 固定为项目根，便于定位语料与 `data/chroma/`。

## 5 个工具与 D4 智能体的对应

| 工具 | 类型 | D4 智能体 |
| - | - | - |
| `bom_neighborhood_query` | 业务库只读 + PLM 导出快照 | A2 BOM 邻域查询 |
| `doc_search` | RAG，返回文件 + 页码 | A3 指导书 / 工序卡检索 |
| `impact_item_write` | 业务库写（draft） | A4 影响清单合并 |
| `signoff_submit` | 业务库写（append-only） | A5 会签 |
| `change_log_write` | 业务库写（台账） | A5 台账 |

A1（ECN 要点解析）在录入页做写入前置校验，不单独注册 MCP 工具。

## 边界

- 本文件不做 A1–A5 编排、不做人工确认点、不出流程图——那是 D4。
- D3 只验证「LangChain 能建 MCP client 并调用 tools」；工具调用由代码直接发起，
  不需要大模型，符合工厂内网约束。
- 实测数字见 README.md；server 侧说明见 `mcp_server/README.md`。

---

# D4｜五个智能体的流程与状态机

> D4 当日可验证结果＝**一次 ECN 从录入到会签走通**。A1–A5 编排、人工确认闸门、
> 安全件强拦截、运行记录已在 D4 落地（D3 边界里「那是 D4」的部分即指本章节）。

## D4.1　目录

```
agent/
  base.py             # 公共：sys.path 复用后端规则、AgentResult/RunContext/AgentRunLog、独立 DB 会话
  runlog.py           # 6 段运行记录器（追加写 JSONL + 写文件开关）
  llm.py              # 本地 Qwen 封装：get_llm / 三条 LCEL chain / safe_json_invoke（硬超时回退）
  a1_ecn_parser.py    # A1 ECN 要点解析
  a2_bom_neighbor.py  # A2 BOM 邻域查询
  a3_doc_retriever.py # A3 指导书/工序卡检索
  a4_list_merger.py   # A4 影响清单合并 + 人工确认闸门
  a5_signoff_ledger.py# A5 会签与台账（含驳回回流）
  orchestrator.py     # 编排器 + CLI：开一次 MCP session，串 A1→A5
  selftest_d4.py      # 端到端实测（真实 MySQL + 真实 MCP + 真实本地 Qwen）
  mcp_client.py       # D3 客户端（保留，build_connection/unwrap/list_of 被复用）
docs/reports/d4_demo_run.jsonl   # 运行记录交付样例（一次完整闭环，5 行）
```

## D4.2　五个智能体职责与 MCP 工具映射

工具名严格按 `.workbuddy/specs/api_spec.md` / `.workbuddy/specs/requirements.md`，全部经 `MultiServerMCPClient`
+ `client.session("ecn_radar")` + `load_mcp_tools(session)` 调用，会话在编排器里开一次、
`by_name` 传给各智能体，不各自拉起 server，也不直接 import `mcp_server.server` 的普通函数。

| 智能体 | 职责（节点） | MCP 工具 | 写操作落点 |
| - | - | - | - |
| A1 要点解析 | 抽取 → 结构化校验 → `ecn_no` 查重 → 建 `draft` → 出要点包 | `bom_neighborhood_query`（零件号在只读 PLM 快照的存在性校验） | `ecn.*`（SQLAlchemy 直连） |
| A2 BOM 邻域 | `part_no/version/depth=2` 双向邻域 + 历史同类 ECN → 召回优先补列 → `evidence_ready=False` | `bom_neighborhood_query` | 候选暂不落库（由 A4 统一写），输出可观察计数变化 |
| A3 文档检索 | 为缺依据候选构造 query → RAG → 按 `file_name`+`page` 回链 → 补 `evidence_*` → 无命中/低分标 `evidence_missing` | `doc_search`（RAG） | `impact_item.evidence_*`（经 A4 落库） |
| A4 清单合并 | 按 `(ecn_id, object_ref)` 去重 → 必列类型校验 → 写 `draft` → **人工确认闸门** → 规则校验 → `draft→pending` → 基线事件 | `impact_item_write`、`change_log_write` | `impact_item.*`、`ecn.status`、台账基线 |
| A5 会签与台账 | `SIGNOFF_ORDER` 四方会签 → 签字人校验 → 安全件强拦截 → 齐签 `pending→signed` → 台账 `signed→logged` → 人工发布 → 驳回回流 | `signoff_submit`（append-only）、`change_log_write` | `signoff.*`、`change_log.*`、`ecn.status` |

## D4.3　核心护栏：模型只解释，不做业务决策

本地 Qwen（`ChatOllama` + `ChatPromptTemplate` LCEL）**只用于解释与抽取**：

- A1：从 ECN 原文抽 `part_no / version / summary / keywords`；
- A2：给候选集生成一句人话理由；
- A3：生成检索词（依据摘要由命中 excerpt 规则截断，模型不参与命中判定）。

**一律由确定性规则 + `backend/app/rules.py` 决定**：依据校验（`has_evidence`）、
必列类型校验（`assert_submit_rules`）、状态推进（`assert_transition`）、齐签判定
（`latest_effective_signoff`）、安全件拦截（`assert_quality_sign_for_logged`）、
人工确认闸门、签字人真实性与角色匹配。模型输出绝不改写状态、绝不代签。

`safe_json_invoke` 用 `asyncio.wait_for` 做可取消的硬超时：解析失败 / 超时 /
服务不可用一律回退规则策略并在运行记录里标注 `llm_mode=rule_fallback`，
**模型不可用不会让整条业务链失败**。A1 还会对模型结果做结构化校正（实测
`qwen3.5:2b` 会把 ECN 编号误当成 version，规则会把它纠正回 `A`），
模型输出不合法即回退正则取零件号。

## D4.4　两条入口共用同一套状态机

**智能体流水线与 D2 后端 REST 是两条入口，共用同一套 6 张表与同一份
`backend/app/rules.py`，不各建状态机。** `base.py` 把项目根 `backend/` 加入
`sys.path` 后直接 import 后端的 `assert_transition / assert_submit_rules /
has_evidence / latest_effective_signoff / assert_quality_sign_for_logged` 与
`ECN_TRANSITIONS / SIGNOFF_ORDER / REQUIRED_OBJECT_TYPES / 各类枚举`，不复制规则逻辑。

写操作边界：

- **ECN 主记录与状态字段**（`ecn.status`）用 SQLAlchemy 直连读写——MCP 没有建 ECN
  的工具，也没有改 ECN 状态的工具；
- **影响项 / 会签 / 台账的业务数据写入**（新增行）**必须通过 MCP tools 完成**；
- `impact_item.status` 由 `draft→confirmed`（以及驳回回流的 `confirmed→draft`）
  属于**状态字段直连**（与 `ecn.status` 同类）：`impact_item_write` 只产 `draft` 行，
  没有改状态的工具，故状态推进按「状态字段直连」口径用 ORM 赋值完成；
- 本会话 engine 用 `READ COMMITTED`，保证能立即读到 MCP server 独立连接已提交的写入。

## D4.5　人工确认闸门（题面红线：在提交会签之前）

`HumanGate` **默认拒绝**。只有显式传入真实确认人才放行：

```bash
# CLI
uv run python agent/orchestrator.py --text "..." --confirm engineer1
# Python
await run_pipeline(text, confirmed_by="engineer1")
```

`confirmed_by` 必须是 `sys_user` 中真实存在、非管理员的用户。未确认时 A4 **停在
`draft`**，输出待确认清单（每条含影响对象、`evidence_file`+`evidence_page`、来源），
**绝不调用提交、绝不推进状态、绝不写基线事件**，编排器直接跳过 A5。
影响项在闸门之前以 `draft` 写入，供人工增删改后再勾选确认。

## D4.6　状态机、安全件强拦截、不自动发布

状态跃迁复用 `ECN_TRANSITIONS`：`draft→pending→signed→logged→published`，
驳回回流 `pending→draft`。

- **A5 按 `SIGNOFF_ORDER` 工艺→质量→采购→车间**逐方调 `signoff_submit`，
  每次确认/驳回都 append-only 新增一行，绝不覆盖历史行；
- 签字人必须真实存在、角色与入参匹配，**管理员代签 / 跨角色代签一律拒绝**；
- `safety_flag=1` 的 ECN 进 `logged` 前强制 `assert_quality_sign_for_logged`：
  质量部本人已批准且 `approver` 为真实 QUALITY 用户，缺签/假签一律禁止（1008）；
- **四方最新一条有效会签全 approved** 才 `pending→signed`；
- **不自动发布**：`logged→published` 仅当编排器显式 `publish=True` 且
  `published_by` 为真实用户时发生，默认停在 `logged`；代码里没有任何定时、
  后台或循环触发点；
- 驳回回流：append rejected 行 → `pending→draft` → 影响项回 `draft`（清单回可编辑），
  历史 rejected 行与台账行全部保留。

## D4.7　运行记录格式

按 `.workbuddy/specs/api_spec.md` 第 4 节，每个智能体每次调用记录 **6 段**：
`任务判断 → 工具选择 → 调用参数 → 返回结果 → 写操作 → 失败处理`，
追加写 JSONL 到 `docs/reports/d4_demo_run.jsonl`（中文键便于人工核对，
另带 `tool_names` 供统计工具覆盖面、`llm_mode` 标注模型状态）。

`RunLogger(enabled=...)` 提供**关闭文件写入的开关**：编排器读环境变量
`ECN_RUNLOG_ENABLED`（默认 1）；`selftest_d4.py` 置 0，反复运行不撑大样例文件；
需要出交付证据时用 CLI 跑一次完整闭环即可。

## D4.8　端到端复现命令

```bash
# 前置：D3 语料入库（幂等，已入库可跳过）
uv run python mcp_server/ingest.py

# D3 回归（不破坏 5/5）
uv run python agent/mcp_client.py

# D4 端到端实测：真实 MySQL + 真实 MCP session + 真实本地 Qwen
uv run python agent/selftest_d4.py                 # 默认含一次真实 Qwen 路径（短超时容忍回退）
uv run python agent/selftest_d4.py --no-llm       # 纯规则，最快，CI 友好
uv run python agent/selftest_d4.py --llm-timeout 90

# 编排器 CLI 各分支
uv run python agent/orchestrator.py --text "..."                       # 不确认 → 停 draft（闸门）
uv run python agent/orchestrator.py --text "..." --confirm engineer1   # 闭环 → 停 logged（默认不发布）
uv run python agent/orchestrator.py --text "..." --confirm engineer1 --publish --published-by workshop1
uv run python agent/orchestrator.py --text "..." --confirm engineer1 --safety   # 安全件强拦截分支
uv run python agent/orchestrator.py --text "..." --no-llm             # 强制规则策略
```

演示数据用带时间戳的唯一 `ecn_no`，全部标注「本地复现用模拟数据」；重复运行不
重复插同一单、不报错；造的演示记录保留，不删表、不清表、不删数据、不改表结构。

## D4.9　与 5 张流程图的对应关系

| 图 | 节点（实现位置） |
| - | - |
| A1 | ①收原文 ②Qwen 抽取/正则回退 ③结构化校验 ④`ecn_no` 查重 ⑤建 `draft` ⑥出要点包（`a1_ecn_parser.py:run`） |
| A2 | ①收要点包 ②选工具 ③`part_no/version/depth=2` ④双向邻域+历史候选 ⑤补列两类必列 ⑥`evidence_ready=False` ⑦出候选集（`a2_bom_neighbor.py:run`） |
| A3 | ①收候选 ②构造 query ③`doc_search` ④`file_name`+`page` 过滤 ⑤补 `evidence_*` ⑥标 `evidence_missing` ⑦出带依据候选（`a3_doc_retriever.py:run`） |
| A4 | ①收带依据候选 ②去重合并 ③必列校验 ④`impact_item_write` ⑤**闸门默认拒绝** ⑥停 draft 出清单 ⑦`assert_submit_rules`+`draft→pending` ⑧写基线事件（`a4_list_merger.py:run`） |
| A5 | ①收 pending ②`SIGNOFF_ORDER` ③四方 `signoff_submit` ④签字人校验 ⑤安全件强拦截 ⑥齐签 `→signed` ⑦台账 `→logged` ⑧人工发布 `→published` ⑨驳回回流（`a5_signoff_ledger.py:run` / `run_reject`） |

## D4.10　环境变量

| 变量 | 默认值 | 说明 |
| - | - | - |
| `DB_URL` | `mysql+pymysql://root:root@127.0.0.1:3306/ecn_radar?charset=utf8mb4` | 业务库连接串（与 `mcp_server/config.py` 一致） |
| `ECN_OLLAMA_MODEL` | `qwen3.5:2b` | 本地模型 |
| `ECN_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama 地址 |
| `ECN_LLM_TIMEOUT` | `90`（`--llm-timeout` 可覆盖） | 单次模型调用硬超时秒数，`ChatOllama` 与 `asyncio.wait_for` 共用，超时即回退 |
| `ECN_LLM_ENABLED` | `1` | 置 `0` 强制全程规则（CI 无模型复跑） |
| `ECN_RUNLOG_ENABLED` | `1` | 置 `0` 关闭运行记录写文件 |

## D4.11　已知取舍

1. **小模型抽取能力有限**：`qwen3.5:2b` / `qwen3:1.7b` 会误判字段（如 version
   抽成 ECN 编号），故所有抽取结果都过确定性规则校正；本机该模型为 thinking 型、
   CPU 冷启动慢，`ECN_LLM_TIMEOUT` 到点即回退，`llm_mode=rule_fallback` 是正常路径。
   需要稳定演示模型抽取可换 `ECN_OLLAMA_MODEL=qwen3:1.7b` 或调大超时。
2. **离线哈希向量无语义泛化**：`doc_search` 用字符 bigram 哈希向量（D3 取舍），
   只做字面匹配，命中稳定性依赖关键词重叠；不包装成语义检索。
3. **安全件四方齐签受 D3 工具约束**：`signoff_submit` 对 `safety_flag=1` 只开放
   质量角色本人签，其它角色的会签被工具拒绝，故安全件演示重点是**拦截分支**
   （缺质量签禁止进 `logged`、管理员代签被拒），完整四方齐签闭环以普通件演示。
4. **召回优先**：漏列不可接受、误列可接受；A2 双向邻域不过滤版本、历史同类 ECN
   全状态列出，A3 命中不足也尽量补齐依据，代价是候选偏多、说明文字偏长。
5. 语料 / BOM 快照 / 演示账号全部为「本地复现用模拟数据」，与甲方真实数据无关。

## D4.12　自检覆盖

`selftest_d4.py` 覆盖 10 类断言：未确认闸门、正常闭环、默认不发布、漏列拦截、
无依据拦截、安全件强拦截、会签 append-only（含驳回回流）、依据可回链、模型回退、
RAG+业务库工具真实调用；结尾打印 `PASS x / FAIL y`，失败退出码非 0。
运行结果以 `uv run python agent/selftest_d4.py` 的实际输出为准，由主调度统一验收。

## D4.13　本地模型的真实取舍

第 5 轮反馈循环针对的是「D4 19/19 全绿但 `llm_mode` 全是 `rule_fallback`」：
绿灯来自兜底，并不等于本地模型路径真的走通过。以下都是本机真实实测，如实记录：

- Ollama 在 `http://127.0.0.1:11434` 正常，已装 `qwen3.5:2b`、`qwen3:1.7b`、`bge-m3:latest`。
- **短 prompt 能返回**：只要求输出 `part_no` / `keywords` 两个字段时，`qwen3.5:2b`
  同步 / 异步、带不带 `format="json"` 都能在 **20 秒左右**返回。
- **复杂指令会陷长生成**：原 `extract_chain()` 一次要 4 个字段（`part_no` / `version` /
  `summary` / `keywords`）+ 长中文指令，`asyncio.wait_for(..., timeout=30)` 超时；
  把上限放到 **150 秒仍然超时**——不是冷启动，是 2B 模型被复杂指令拖进长生成。
- **耗时波动、抽取质量有限**：改短 prompt 后 `qwen3.5:2b` 39.3 秒返回，却把
  `ECN-2026-014` 误当成 `part_no`；`qwen3:1.7b` 60.8 秒返回且抽对
  `B1-CAL-4821`。本机耗时波动 **8~60 秒**，小模型抽取质量不稳定。
- **thinking 型模型的默认长思考**：本机 `qwen3.5:2b` 是 thinking 型，LangChain 的
  `ChatOllama` 默认让它走 chat 思考模式；第 5 轮实测即便用上面的短 prompt，一次抽取
  90 秒仍未返回（`TimeoutError`），并非冷启动。关闭 `reasoning`（对应 Ollama
  `think=false`）并用 `num_predict` 限制生成长度后，三条 chain 实测 **1.5~4 秒**返回
  且 `llm_mode=llm`。这也是「19/19 全绿却全是兜底」的另一层根因。

据此采取的策略（不把模型包装成「稳」）：

1. **短 prompt + 关闭思考**：`extract_chain()` 只要求 `part_no` / `keywords`，并明确
   「直接输出一行 JSON，不要思考过程、不要解释」；`reason_chain()` / `query_chain()`
   同样压短。`get_llm()` 关掉 `reasoning`、用 `num_predict` 限制生成长度——本机实测
   这是让短 prompt 数秒返回、而不是陷入长思考的关键。
2. **90 秒超时且两处一致**：`LLM_TIMEOUT` 默认由 30 改为 **90**（`ECN_LLM_TIMEOUT`
   仍可覆盖），`ChatOllama(timeout=...)` 与 `asyncio.wait_for(..., timeout=...)`
   共用同一个值，不再一个 90 一个 30 互相打架。
3. **关键字段规则优先**：`part_no` / `version` / `ecn_no` 一律以 A1 的规则抽取与
   正则校验结果为准；模型给的零件号只是「建议」，必须过 `PART_RE` 完整校验、与原文
   一致、不是 ECN 编号才被考虑，否则用规则值。`keywords` / `summary` 属解释性字段，
   可用模型结果。**模型只做抽取建议与解释，绝不参与状态推进、签字、依据校验等业务决策。**
4. **回退原因可见**：`safe_json_invoke` 成功打印 `[llm] ok elapsed=<秒>`，失败打印
   `[llm] fallback reason=<异常类型>: <简短原因>`，并把 `reason` / `elapsed_s` 写进
   模块级 `LAST_FALLBACK_REASON`；原因只留在日志与模块变量里，不塞进返回的业务
   payload、不污染下游。另有可选 `timeout` 参数，服务不可用用例可传短值。
5. **模型不可用不阻断业务链**：连接失败 / 超时 / 非 JSON 一律 `rule_fallback`，
   整条业务链照常跑完；`ECN_LLM_ENABLED=0` 可强制全程规则。

## D4.14　真实模型路径的独立证明（llm_smoke）

```bash
uv run python agent/llm_smoke.py
```

`llm_smoke.py` 不跑业务链、不连 DB / MCP，只用 `extract_chain()` + `safe_json_invoke()`
对一段固定示例 ECN 原文做**一次真实模型调用**：断言 `llm_mode == "llm"`、返回是 dict
且含 `part_no` 与 `keywords` 字段，并打印模型名、`base_url`、耗时、`llm_mode` 与模型
原始输出摘要，结尾打印 `PASS / FAIL`。模型把 ECN 编号误当零件号也算通过——这里只证明
链路确实调用了模型，关键字段由 A1 的规则校正。

**这一条专门用来证明真实模型路径，而不是只看兜底绿灯**：服务不可用或超时时它不静默
降级，会打印 `[llm] fallback reason=...`、提示「本机模型不可用，请用
`ECN_LLM_TIMEOUT=120` 重试或检查 Ollama」，并以非 0 退出码结束。与 selftest 的 9c
（Ollama 在线时断言至少一个智能体 `llm_mode=llm`）互补：selftest 证明业务链里模型
可用，smoke 提供一条最短、最严格的独立证据。
