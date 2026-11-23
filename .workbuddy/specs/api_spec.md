# api_spec.md — 接口与工具约定

> 统一返回 `{code, msg, data}`；入参出参一律 Pydantic V2；受保护接口需登录（JWT）。
> 页面 ≤5，每个页面至少一个业务动作；写操作落点见 `db_schema.md` 第 4 节。

## 1　页面与动作映射

| # | 页面 | 谁用 | 业务动作 | 主要接口 |
| - | - | - | - | - |
| 1 | 登录 / 注册 | 全部 | 登录、注册 | `/auth/*` |
| 2 | ECN 录入 | 工艺员 | 新增 / 修改 ECN 要点 | `/ecn` |
| 3 | 影响项核对 | 工艺员 | 查看列表与依据、**增删改**、**依据回链（检索 → 预览原文 → 回填）**、提交会签 | `/impact-items`、`/impact-items/{id}`、`/docs/search`、`/docs/preview`、`/ecn/{id}/submit` |
| 4 | 会签 | 工艺 / 质量 / 采购 / 车间（四方齐签） | 确认或驳回 | `/signoffs` |
| 5 | 变更台账 | 工艺员 / 车间 | 登记台账、`A → B` 换版展示、通知换版、**人工发布** | `/change-logs`、`/ecn/{id}/publish` |

## 2　REST 接口清单

| 方法 | 路径 | 说明 | 人工确认 |
| - | - | - | - |
| POST | `/auth/register` | 注册（密码哈希存储） | 否 |
| POST | `/auth/login` | 登录，返回 JWT | 否 |
| GET/POST | `/ecn` | 列表（分页 + 按 `part_no` / `status` 筛选）、新增 | 否 |
| GET | `/ecn/next-no` | 建议下一个 ECN 编号（当前年 + 最大序号 +1），供新增自动填充 | 否 |
| GET | `/ecn/part-candidates` | 零件号 / 版本候选（去重排序），供新增模糊查询 | 否 |
| GET/PUT/DELETE | `/ecn/{id}` | 详情、修改、删除 | 否 |
| POST | `/ecn/{id}/submit` | 提交会签：`draft → pending` | **是** |
| POST | `/ecn/{id}/withdraw` | 撤回提交：`pending → draft`；仅工艺员、仅本轮无任何会签表态。**不写 signoff**，只记台账事件「撤回提交」（与「退回」区分：退回是会签人撤回已确认的表态，必须写留痕） | **是** |
| POST | `/ecn/{id}/publish` | 发布换版：`logged → published` | **是，禁止自动调用** |
| GET/POST | `/impact-items?ecn_id=` | 影响项列表（分页）、新增 | 否 |
| GET | `/impact-items/bom-rows?part_no=` | 只读 BOM 快照按零件号定位行号与父子关系（不写 PLM） | 否 |
| PUT/DELETE | `/impact-items/{id}` | 增删改影响项 | 否 |
| GET | `/docs/candidates` | 已登记依据文件 + 页码候选（只读 `doc_index`），供模糊选择 | 否 |
| GET | `/docs/search?q=&part_no=&top_k=` | **D5 真实 MCP RAG**：经 `doc_search` 返回文件 + 页码 + 分块 + `preview_url` | 否 |
| GET | `/docs/preview?file_name=&page=` | 按依据出处返回该页原文（只读校验 `doc_index` 登记，标注模拟数据） | 否 |
| GET/POST | `/signoffs?ecn_id=` | 会签记录、确认 / 驳回 | **是** |
| GET/POST | `/change-logs?ecn_id=` | 台账列表、登记 | 是 |
| GET | `/audit/history` | 只读汇总现有 4 张表的历史操作留痕（建单/影响项/会签/台账），不新增表 | 否 |

### D5 文档检索契约（2026-11-13 已落地）

- `/docs/search` 由 `backend/app/mcp_bridge.py` 经 **MCP 协议**（LangChain `MultiServerMCPClient` + `load_mcp_tools`）拉起 `mcp_server` 调 `doc_search`，不是普通函数直调；每次调用串行化，25s 硬超时。
- 返回 `data = {query, part_no, top_k, items[], returned, enabled: true, source: "mcp:doc_search"}`；`items[]` 每条含 `file_name / page / excerpt / score / part_no / doc_version / chunk_id / preview_url`。
- 空命中如实返回 `items: []`，不伪造；工具失败 / 超时返回 `code=1500 / HTTP 503` 且 `msg` 带原因，**不降级成 D2 占位**。
- `/docs/preview` 只按 `file_name + page` 精确匹配语料并只读 `SELECT doc_index` 校验登记，找不到返回 404。原文是本地复现用内联模拟文本（`simulated: true`），不是真实 PDF。
- 依据出处仍以 `evidence_file + evidence_page` 均非空为准；**字段非空不等于可回链**，演示数据文件名必须与 `mcp_server/corpus/docs_data.py` / `doc_index` 一致（第 6 轮反馈循环）。

业务约束（对应验收 F-05）：`ecn_no` 唯一；状态只能按 `db_schema.md` 第 3 节转换；无依据出处的影响项不得进入待签清单；安全件缺质量部签字不得进入 `logged`。非法输入与越权访问需返回明确错误码。

## 3　MCP 工具清单

**MCP server**：用 `mcp SDK` 建独立进程，注册以下 tools；**MCP client**：用 LangChain 的 API 创建并调用。工具走 MCP 协议，不用普通函数封装代替。

| tool | 类型 | 入参 | 出参 | 写 / 读 |
| - | - | - | - | - |
| `bom_neighborhood_query` | 业务数据（PLM 只读导出） | `part_no, depth` | 邻域节点、替代料标记、BOM 行号 | 只读 |
| `doc_search` | **RAG** | `query, part_no, top_k` | 命中分块 + `file_name` + `page_no` + `doc_version` | 只读 |
| `impact_item_write` | 业务数据库 | `ecn_id, items[]` | 写入 / 更新后的影响项 | **写** |
| `signoff_submit` | 业务数据库 | `ecn_id, role, opinion` | 会签状态与留痕 | **写** |
| `change_log_write` | 业务数据库 | `ecn_id, from_version, to_version` | 台账记录 | **写** |

红线约束：`bom_neighborhood_query` 只读，不提供任何写 PLM 的 tool；不注册自动发布类 tool；`signoff_submit` 的签字人必须在 `sys_user` 中真实存在、角色匹配、管理员不得代签，且每次会签 append-only 新增一行。

> **安全件口径（D4 第 4 轮反馈循环修订）**：「安全件必须质量部人工签」是进入 `logged` 的**必要条件**，不是排他条件——工艺 / 采购 / 车间在安全件上仍按四方顺序正常会签，工具层不得因 `safety_flag = 1` 拒绝非质量角色。真正的硬校验落在 `backend/app/rules.py: assert_quality_sign_for_logged`：进入 `logged` 前，必须有 `role = 质量` 的最新一条有效会签为 `approved`，且 `approver` 是 `sys_user` 中真实的质量部本人。把必要条件实现成排他条件会导致安全件四方永远无法齐签、业务链死锁。

## 4　5 个智能体与工具映射

| # | 智能体 | 调用工具 | 落点 |
| - | - | - | - |
| A1 | ECN 要点解析 | `impact_item_write`（前置校验） | `ecn.*` 新增 |
| A2 | BOM 邻域查询 | `bom_neighborhood_query` | 候选影响项（draft） |
| A3 | 指导书 / 工序卡检索 | `doc_search` | `impact_item.evidence_*` |
| A4 | 影响清单合并 | `impact_item_write` | 增删改 + `draft → confirmed` |
| A5 | 会签与台账 | `signoff_submit`、`change_log_write` | `signoff.*`、`change_log.*` |

每个智能体需输出流程图（节点作用逐个标注），并保留运行记录：任务判断 → 工具选择 → 调用参数 → 返回结果 → 写操作 → 失败处理。

## 5　失败与兜底

- RAG 无命中或分数低于阈值：影响项标注「依据缺失」，禁止进入待签清单，转人工补录。D5 前端在首次零命中时自动放宽到 `part_no` 兜底检索一次（召回优先、宁可多列），仍无命中则如实展示空态。
- MCP 工具连续失败 / 超时：停止重试、返回 503 并带可见原因，不做静默降级；前端提示人工核对文件与页码后回填依据。
- `bom_neighborhood_query` 超时：缩 `depth`、走索引，不做 18 万行全图遍历。
- 工具连续两次失败：停止重试、转人工录入、样本进 badcase 集。
- 阈值统一往「多列」偏（漏列不可接受、误列可以接受），并在评估报告中说明取舍。
