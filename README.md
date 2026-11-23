# ECN 影响雷达 — WorkBuddy + Harness 结课项目

> B1 汽车零部件 Tier1｜ECN 工艺变更影响范围核对。7 天交付（D1–D7）。
> 口径事实源：`.workbuddy/specs/requirements.md`（含 12 问拍板口径）+ `.workbuddy/memory/MEMORY.md`（长期记忆）。

## 这是什么

单点业务工具：给一张 ECN，产出带依据出处的**影响清单**和可追溯的**会签台账**。
五条动作链：录入 → 核对（召回 + 补依据）→ 人工确认闸门 → 四方会签 → 台账换版 → 人工发布。
不是平台 / 中台 / 问答框（红线禁止升维与降维）。详见 harness 规范 `.workbuddy/specs/requirements.md`。

## 快速开始

```bash
uv venv --python 3.12 .venv
uv sync
mysql -u root -p < .workbuddy/specs/db_schema.sql   # 只建 6 张表到业务库 ecn_radar
uv run python backend/seed.py           # 可选：灌入演示数据
uv run uvicorn app.main:app --app-dir backend --port 8000          # 终端 1：后端
cd frontend && npm install && npm run dev -- --host 127.0.0.1      # 终端 2：前端 5173
```

浏览器打开 `http://127.0.0.1:5173/login`，五个演示账号一键填充，统一口令见 `backend/seed.py`。
演示前若库被测试脚本污染：`uv run python docs/build_demo_data.py --reset`（幂等，恢复 23 张干净演示单：`ECN-2026-0001..0004` + `0101..0119`，覆盖五态；另有 5 个内置演示账号）。

> 首次文档检索会拉起 MCP server + Chroma，约 5 秒；同一后端进程内复用 MCP 会话，后续检索约 0.1 秒。

## 目录结构（一眼看懂）

```
ecn_radar/
├─ AGENTS.md / README.md / LICENSE / Dockerfile / docker-compose.yml      ← 入口 / 说明 / 许可 / 部署
├─ pyproject.toml / uv.lock                                               ← 依赖（根目录：工具链约定）
├─ backend/     后端 FastAPI + 6 张表模型 + 测试
├─ frontend/    前端 Vue3 五个业务页面 + 管理员用户页
├─ agent/       A1–A5 五个智能体 + 编排器
├─ mcp_server/  MCP server + 语料 + 入库
├─ docs/        脚本与素材（见下）
└─ .workbuddy/  harness 全部治理资产（勿删）
   ├─ specs/    requirements.md / db_schema.md / db_schema.sql / api_spec.md
   ├─ memory/   长期口径 + append-only 日志
   ├─ skills/   审查技能（一技能一目录）
   └─ hooks/    红线护栏 + 设置

docs/
├─ *.py                 可运行脚本：演示(e2e)/评估/注入漏检/建演示数据/生成流程图
├─ assets/              可视化素材：flowcharts（5 张智能体流程图）/ pdfs（生成件 + 公开质量案例）/ screenshots（D5/D6 界面验收截图 10 张）/ video（讲解视频+配音）
├─ reports/             运行结果：评估 JSON / 运行日志 / 智能体运行记录
├─ 项目文档/             D7 逐字稿（讲解资料，单独提交）
└─ archive/             一次性迁移脚本（已用完，留档）
```

> 规律：**根目录是"跑什么的"，docs/assets 是"看什么的"，docs/reports 是"跑出来什么"，.workbuddy 是"记住什么 + 按什么规矩做"（memories/specs/skills/hooks 全在这里）。**

## 目录与六大组件

| 组件 | 落地位置 |
| - | - |
| ① 上下文工程 | `AGENTS.md` + `.workbuddy/specs/` 下三份规范按需 Read |
| ② Agent 专业化 | `AGENTS.md` 子代理分工表（Plan / general-purpose / Explore） |
| ③ 持久化记忆 | `.workbuddy/memory/MEMORY.md` + `YYYY-MM-DD.md`（append-only，跨会话延续，勿删） |
| ④ 架构护栏 | `.workbuddy/settings.json` + `.workbuddy/hooks/*.py` + Ask / Plan 模式 |
| ⑤ 反馈循环 | 验收 → 更新 `.workbuddy/skills/ecn-impact-audit/SKILL.md` → 追加日志 → 同任务复跑 |
| ⑥ 熵管理 | skills 一技能一目录、可禁用、标注「在用 / 合并 / 下线」、日志蒸馏 |

## 结课验收清单（全部实测，数字可直接引用）

- [x] 10 条硬规则、5 个子代理角色、harness 六大组件（见 `AGENTS.md`）
- [x] 页面 ≤5 业务 + 1 管理员页、业务表 6 张、每页有真实写操作
- [x] 登录 + 管理员添加用户 + 5 套 CRUD；重启持久化；非法输入/未登录被拒（HTTP 冒烟 69/69）
- [x] 5 个智能体 A1–A5 钉在一条链上，5 张流程图共 43 节点（`docs/assets/flowcharts/A1..A5.svg`）
- [x] MCP server（5 工具）+ LangChain client；1 个 RAG + 4 个业务库工具（server 17/17、client 5/5）
- [x] 影响项可回链依据（文件 + 页码）；阈值往多列偏；人工确认闸门在提交会签前；依据原文可直接打开 PDF（生成件来自固定语料，另有 12 份公开真实案例：NHTSA / GPO / 中国政府网 / 市场监管总局 / 国家能源局，来源见 `mcp_server/corpus/docs_data.py` 的 `source_url`）
- [x] 红线三层保障：界面二次确认 + 后端规则 + 工具执行前钩子（护栏自测 9/9）
- [x] 七轮反馈循环已固化进 `SKILL.md`，每轮「先改规则 → 再修代码 → 同任务复跑」
- [x] 90 秒演示路径（`uv run python docs/d5_e2e.py` PASS 37/37）
- [x] 角色差异：按角色显隐导航与落地工作台；业务数据共享是正确设计，差异在权责
- [x] 评估三行数字（干净演示库、`docs/d6_evaluate.py` 可复跑）：检索召回 **13/13=100%**、页码精确率 **13/13=100%**；端到端 BOM 对象召回 **4/4=100%** / 依据文档召回 **7/7=100%** / 边界样本 **3/3**（A3 多意图 query + top_k 融合 + 类型前缀分配修复了原 1/7 短板）；编制时长取 `created_at→首次提交会签`，人工基线 3.5h 属甲方估计非自测成果；干净库会签轮次 6 份已提交 ECN 均为 1 轮
- [x] 注入漏项测漏检：5 样本检出率 **5/5=100%**（`uv run python docs/d7_inject_miss_test.py`；A3 修复后原 INJ-01 作业指导书换版与 INJ-05 通用 SOP 均已命中）
- [x] 项目二 RAG 增强（`mcp_server/rag_strategies.py` + `backend/app/routers/docs.py`，11 个文档端点）：4 种检索策略按检索前(query 改写)/检索中(字面分融合)/检索后(依据齐全重排)/进阶(KG 增强)四层生效，可独立开关，**默认关闭时与改造前逐字节一致**；文件上传与格式校验（.txt/.md/.json、空文件/超 2MB 拦截）、真流式逐字 SSE（`/docs/chat-stream`）、可编辑提示词模板（custom + 占位符）、双模板并列对比（`/docs/chat-compare`）、同题 A/B 回答级对比、切块预览、在线入库（管理员、可删）、评估集导入导出（`--export-set/--import-set`）与策略前后对比导出（`--compare-export`）
- [x] 项目三 Agent 增强（`agent/intent_router.py` + `orchestrator.run_preview` + `backend/app/routers/agent.py`）：确定性关键词路由（ROUTINE/MISS_SCAN/VERSION_CHANGE，**模型不选工具**）、5 步执行计划、完整 6 段 Trace（首条 ROUTER）、SSE `GET /agent/preview-stream` 逐段推送；回归 D4 19/19、图编排 15/15、HTTP 冒烟 69/69 全绿
- [x] 交付物：源码 + 设计文档（`AGENTS.md` / `.workbuddy/specs/` 三份规范）+ 5 张智能体流程图（`docs/assets/flowcharts/`）+ `LICENSE`（MIT）+ git 历史（`git log --oneline`）+ D7 逐字稿（`docs/项目文档/13-D7-逐字稿.md`）与讲解视频（`docs/assets/video/ecn_radar_explainer.mp4`，含 6 段配音与 `build_video.py`）

## 长期记忆（勿删）

`.workbuddy/memory/` 是项目跨会话的持久化记忆：`MEMORY.md` 存放长期口径，`YYYY-MM-DD.md` 是每日 append-only 日志。
会话重置后靠它们恢复上下文，不属于"可删的过程文档"。

## 技术栈

Vue3 + TS + Element Plus / FastAPI + Pydantic V2 / MySQL 8 / Chroma / LangChain / MCP SDK / Ollama(qwen3.5:2b) / Python 3.12 / git。
