# db_schema.md — 数据设计（业务表 ≤6）

> 依据：`requirements.md` 第 5 节动作清单、第 6 节红线；《01》P5 表数上限。
> 所有 DDL 先由 `Plan` 子代理输出 SQL 草案，人工确认后执行；DROP / ALTER / TRUNCATE 由钩子拦截。

## 1　表清单（6 张，含 1 张主表 + 1 张状态 / 历史表）

| # | 表名 | 关键字段 | 作用 | 谁会写 |
| - | - | - | - | - |
| 1 | `sys_user` | `id, username, password_hash, role, created_at` | 登录注册与角色（工艺员 / 质量 / 采购 / 车间 / 管理员） | 管理员、注册 |
| 2 | `ecn` | `id, ecn_no(UK), title, part_no, part_version, summary, safety_flag, status, created_by, created_at` | **主表**：一份 ECN 一条 | 工艺员（A1） |
| 3 | `impact_item` | `id, ecn_id(FK), object_type, object_ref, evidence_file, evidence_page, evidence_bom_row, source, status, updated_by, updated_at` | 影响项 + 依据出处；`source` 区分 agent / manual | 工艺员、A2 / A3 / A4 |
| 4 | `signoff` | `id, ecn_id(FK), role, approver, opinion, status, signed_at` | **状态 / 历史表**：会签意见与留痕 | 会签人（A5） |
| 5 | `change_log` | `id, ecn_id(FK), action, from_version, to_version, operator, workshop_notified, published_at` | 变更台账与换版记录 | 工艺员（A5） |
| 6 | `doc_index` | `id, doc_type, file_name, page_no, part_no, doc_version, chunk_id, has_text_layer` | RAG 元数据索引；原文入 Chroma | 入库脚本 |

## 2　PLM 只读数据不进 MySQL 业务表

BOM 树（18 万行）、工序卡（1.1 万张）为 PLM 导出，落在 `data/plm_export/`，由 MCP 工具 `bom_neighborhood_query` **只读**加载并建索引。

理由：① 题面第 ⑥ 节「不得改写 PLM 里的 BOM」，导出数据不应有写路径；② 计入业务表会突破 ≤6 张上限；③ 单零件号 N 层邻域查询不需要全量图计算。

## 3　状态机

```
ecn.status        draft → pending → signed → logged → published
impact_item.status draft → confirmed → signed / rejected
signoff.status    pending → approved / rejected
```

- `rejected` 回流：`signoff.status = rejected` → `ecn.status` 回 `draft` → 影响清单退回 `draft` 重算（D1 第 9 问 A 已拍板「退回工艺员重算」）。`signoff` 为 append-only 留痕表，每次确认 / 驳回都新增一行，绝不覆盖历史行；`pending → signed` 必须四方（工艺 / 质量 / 采购 / 车间）各有最新一条 approved 记录。
- `logged → published` **只能由人触发**，钩子拦截任何代码级自动发布。
- 状态只能按上述规则转换，非法跃迁由业务约束拒绝（对应验收 F-05）。

## 4　写操作落点（P5 第五条的「至少一处」）

| 触发者 | 表.字段 | 值变化 | 人工确认点 |
| - | - | - | - |
| 工艺员点「提交会签」 | `impact_item.status` | `draft → confirmed` | **是，且在提交会签之前** |
| 工艺员点「提交会签」 | `ecn.status` | `draft → pending` | 是 |
| 质量部会签人 | `signoff.status` | `pending → approved` | **是；安全件强制** |
| 会签驳回 | `signoff.status` / `ecn.status` | `pending → rejected` / `pending → draft` | 是 |
| 工艺员登记台账 | `change_log.*` | 新增一行，`ecn.status → logged` | 是 |
| 人工点「发布」 | `ecn.status` | `logged → published` | **是，禁止自动** |

## 5　约束与索引

- `ecn.ecn_no` 唯一；`impact_item (ecn_id, object_ref)` 唯一，避免重复列项。
- `impact_item.status = confirmed` 时，`evidence_file` 与 `evidence_page` **均须非空**（D1 第 1 / 6 问 A：文件名 + 页码即为有效依据）；`evidence_bom_row` 仅作补充定位，不单独构成依据。无依据不得进入待签清单。此条在 D2 按本人拍板口径收紧，与 `backend/app/rules.py:has_evidence` 一致。
- `safety_flag = 1` 的 ECN，缺少 `role = 质量` 且 `status = approved` 的 `signoff` 记录时，禁止进入 `logged`。
- 常用索引：`ecn(part_no, part_version)`、`impact_item(ecn_id, status)`、`signoff(ecn_id, role)`、`doc_index(part_no, doc_version)`。

## 6　验收口径如何落到数据

| 验收指标 | 取数方式 |
| - | - |
| 单份 ECN 编制时长 | `ecn.created_at` → 首次 `status = pending` 的时间差，**纯编制、不含会签等待**（D1 第 11 问 A 已锁定）。因 6 表禁止改结构且 `updated_at` 会被覆盖，首次 pending 时刻取 `change_log` 中该单最早的 `action = 提交会签` 记录的 `created_at` |
| 影响项召回率 | 以**会签后最终清单**为准；历史 980 组不当金标准 |
| 会签往返轮次 | `signoff` 中同一 `ecn_id` 的 `rejected` 次数 + 1 |
| 每条影响项能否查到依据 | `impact_item` 中依据字段非空率，且能回链 `doc_index` / BOM 行 |

## 7　演示数据（D2 准备）

- 至少 3 个测试账号覆盖工艺员 / 质量 / 车间三种角色；
- 一份普通 ECN、一份安全件 ECN（用来演示强制人工签）、一份会签驳回 ECN；
- BOM 邻域导出样本限定单零件号 N 层，不做 18 万行全量；
- 全部标注「本地复现用模拟数据」，与甲方真实数据区分。
