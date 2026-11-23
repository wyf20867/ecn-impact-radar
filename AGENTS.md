# AGENTS.md — ECN 影响雷达 Harness 唯一可信源

> 本文件是项目顶层规则入口，等效于 `CLAUDE.md`。所有子代理都服从本文件。
> 口径事实源：`.workbuddy/specs/requirements.md`（含 12 问拍板口径）+ `.workbuddy/memory/MEMORY.md`（长期口径）。
> harness 规范文档（requirements / api_spec / db_schema）统一收在 `.workbuddy/specs/`；README.md 保留在根目录。

## 项目总述

- 名称：ECN 影响雷达（B1 汽车零部件 Tier1｜ECN 工艺变更影响范围核对）
- 交付周期：**7 天（D1–D7）**；题面变更说明：**无**，不缩小范围、不改数字
- 技术栈：Vue3 + TS + Element Plus / FastAPI + Pydantic V2 / MySQL 8 / Chroma / LangChain / MCP SDK
- 环境：Python 3.12，`uv` 管理依赖，命令一律 `uv run` / `uv add` 前缀；git 全程提交
- 开发范式：Harness 六大组件驱动，主会话调度窄角色子代理协同开发
- 业务主线：ECN 录入 → 影响项（带依据出处）→ 人工增删改 → 提交会签 → 台账 / 换版 → 确认或驳回

## 全局硬性规则（不可豁免）

1. 不得自动发布变更到车间；发布必须由人触发。
2. 不得改写 PLM 里的 BOM；PLM 只读，导出数据只读引用。
3. 涉及安全件的变更必须质量部人工签，系统不得代签。
4. 系统只在工厂内网；本地是复现环境，目标环境为工厂内网，不对外发数据。
5. 错误容忍：漏列不可接受、误列可以接受 → 阈值往「多列」偏；人工确认点必须放在**提交会签之前**。
6. 每条影响项必须能回链到依据出处（文件 + 页码 / BOM 行号），无依据的项不得进入待签清单。
7. 历史 980 组影响清单本身有漏项，**不得当标准答案**；召回率须用弱监督 + 抽样人工复核论证。
8. 接口遵循 RESTful，统一返回 `{code, msg, data}`，入参出参一律 Pydantic V2。
9. 数据库变更先输出 SQL 脚本；DROP / ALTER / TRUNCATE 必须人工确认，禁止直接执行。
10. 新增代码带基础注释；TS 类型完整、Python 类型注解齐全；校验发现问题 → 先更新对应 Skill → 再复跑同一任务。

## 规模护栏（《01》P5）

- 页面 ≤5、业务表 ≤6、业务代码占比 ≤40%。
- 每个页面必须有至少一个「做」的动作；只有「看」没有「做」的页面删掉。
- 至少一处明确写操作：能指到 `表名.字段` 从什么值变成什么值、由谁触发。
- **禁止升维**：不做流程引擎 / 权限中心 / 报表大屏 / 通用助手，不新增业务域；UI 中不得用「系统 / 平台 / 中台」作为模块名或侧栏分组标题（如管理员分组不叫「系统」）。
- **禁止降维**：不做纯问答框，不删掉写操作与人工确认点。

## 渐进披露（按需 Read，不要一次性全塞进上下文）

| 阶段 | 只加载 |
| - | - |
| 需求澄清 | `.workbuddy/specs/requirements.md` |
| 数据库设计 | `.workbuddy/specs/db_schema.md`、`lint-sql-risk` 类技能 |
| 接口 / 后端 | `.workbuddy/specs/api_spec.md` |
| MCP 与 Agent | `.workbuddy/specs/api_spec.md` + `.workbuddy/specs/requirements.md`；流程图见 `docs/assets/flowcharts/A1..A5-*.svg` |
| 前端页面 | `.workbuddy/specs/requirements.md`、`.workbuddy/specs/db_schema.md`、`.workbuddy/specs/api_spec.md` 第 2 节、`frontend/README.md` |
| 交付验收 | 本文件、`README.md` 验收清单、`.workbuddy/memory/MEMORY.md` |

## 子代理分工（subagent_type 硬隔离）

| 角色 | 类型 | 权限边界 |
| - | - | - |
| 主调度 | 当前会话（Agent 模式） | 拆解、并行委派、汇总、写记忆；不直接写业务代码 |
| 数据库设计 | `Plan` | 只读，只输出 SQL 草案，不落盘不执行 |
| 后端 FastAPI + MCP server | `general-purpose` | 可写，仅 `backend/` 与 `mcp_server/` |
| LangChain MCP client / 智能体 | `general-purpose` | 可写，仅 `agent/` |
| 流程图 / 验收文档 / 记忆 | 主调度（当前会话） | 可写 `docs/`、根目录验收记录、`.workbuddy/memory/`；不写业务代码 |
| 前端 Vue3 + TS | `general-purpose` | 可写，仅 `frontend/` |
| 代码与红线校验 | `Explore` | 只读，只出问题清单，不改代码 |

## 调度策略

- 无依赖任务在同一轮并行委派；前端 / 后端 / 校验互不共享上下文。
- 高危操作（SQL 变更、变更发布、PLM 写入、安全件代签）一律切 Ask / Plan 模式人工确认。
- `PreToolUse` 钩子在工具执行前拦截，优先级高于本文件任何文字规则。
- 每轮完成后把进度追加到 `.workbuddy/memory/YYYY-MM-DD.md`，**append-only，不覆写**。

## 待本人拍板（AI 不得代填）

`.workbuddy/specs/requirements.md` 第 9 节的 12 问（题面第 ⑨ 节四问 + 选题建议八问），本人已拍板（1A 2A 3A 4A 5B 6A 7B 8A 9A 10A 11A 12A）。AI 只能逐问给选项、挑矛盾，答案由本人填写。
