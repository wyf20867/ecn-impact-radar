# ECN 影响雷达 — WorkBuddy + Harness 教学骨架

> B1 汽车零部件 Tier1｜ECN 工艺变更影响范围核对。7 天交付（D1–D7）。
> 口径事实源：`docs/项目文档/00-要求对照与执行口径.md`。本骨架只做上下文与护栏，不含业务代码。

## 快速开始

1. WorkBuddy 新建任务，**工作目录指向本目录**，选 **Agent 模式**。
2. 首条指令显式加载（不要假设会自动读取）：

```text
读取项目根目录的 AGENTS.md，按其中规则加载本项目的 Harness。
先复述你识别到的：① 六大组件分别落在哪些文件 ② 5 个子代理的角色与权限边界
③ 全局硬性规则 10 条 ④ 当前阶段该 Read 哪个规范文档。
本轮不要写任何代码。
```

3. 环境（本机已核实，D2 实测值见 `docs/项目文档/05-D2-验收记录.md`）：

```bash
uv venv --python 3.12 .venv
uv sync                              # 依赖统一在 pyproject.toml / uv.lock
mysql -u root -p < db_schema.sql      # 只建 6 张表到业务库 ecn_radar
uv run python backend/seed.py         # 可选：灌入本地复现用模拟数据
uv run uvicorn app.main:app --app-dir backend --port 8000   # 终端 1：后端
uv run python backend/tests_smoke.py                        # 终端 2：HTTP 冒烟 69/69
cd frontend && npm install && npm run dev                   # 终端 3：Vue3 五个页面（5173）
uv run python docs/d5_e2e.py                               # 终端 4：90 秒演示路径 37/37
uv run python docs/d6_evaluate.py --rag-only               # 终端 5：D6 召回率评估（检索部分，不写库）
```

> 每行各开一个终端；前端 dev server 的 proxy 把 `/auth`、`/ecn`、`/impact-items`、`/signoffs`、`/change-logs`、`/docs`、`/health` 转发到 8000。
> 首次检索会拉起 MCP server 子进程 + Chroma，实测约 11 秒，属正常冷启动。

MySQL 8.0.33 已装于 `D:/mysql-8.0.33-winx64`；系统 Python 为 3.15，本项目固定 3.12，规避 LangChain / Chroma 兼容滞后。**业务库为 `ecn_radar`**：2026-11-13 已清理同名旧项目残留，旧库 12 张表先移入归档库并双份备份，随后按本人拍板连同归档库、空库一并删除；工作库只保留本项目 6 张表。依赖已装齐：`chromadb 1.5.9` / `langchain 1.5.0` / `langchain-mcp-adapters` / `mcp`（FastMCP）/ `langchain-ollama 1.1.0`；本机 Ollama 有 `qwen3.5:2b` / `qwen3:1.7b` / `bge-m3:latest`。实测见 `docs/项目文档/06-D3-验收记录.md` 与 `docs/项目文档/07-D4-验收记录.md`。

## 目录与六大组件

| 组件 | 落地位置 |
| - | - |
| ① 上下文工程 | `AGENTS.md` + `requirements.md` / `db_schema.md` / `api_spec.md` 按需 Read |
| ② Agent 专业化 | `AGENTS.md` 子代理分工表（Plan / general-purpose / Explore） |
| ③ 持久化记忆 | `.workbuddy/memory/MEMORY.md` + `YYYY-MM-DD.md`（append-only） |
| ④ 架构护栏 | `.workbuddy/settings.json` + `.workbuddy/hooks/*.py` + Ask / Plan 模式 |
| ⑤ 反馈循环 | 验收清单 → 更新 `.workbuddy/skills/ecn-impact-audit/SKILL.md` → 追加日志 → 同任务复跑 |
| ⑥ 熵管理 | skills 一技能一目录、可禁用、标注「在用 / 合并 / 下线」、日志蒸馏 |

## 业务红线钩子自测（不启动 WorkBuddy 也能验）

```bash
uv run python .workbuddy/hooks/selftest.py
```

9 类用例覆盖：改写 BOM / 自动发布 / 安全件代签 / 文档放行 / 高危结构变更语句 / 正常代码 / 文档里描述高危语句放行 / 命令夹带绕过 / 跨库表迁移被拦，预期退出码 `2 / 2 / 2 / 0 / 2 / 0 / 0 / 2 / 2`。

载荷统一放在 `.workbuddy/hooks/selftest_cases.json`，命令行保持干净。旧版把载荷内联在命令里，既会被钩子自身误拦，又因为「命令含钩子文件名就整体放行」形成绕过通道；这两处已在 D2 第二轮反馈循环里修掉；末三条用例是回归断言（第三条覆盖 2026-11-13 补进的 `RENAME TABLE` 结构变更）。钩子只对代码文件（`.py/.ts/.tsx/.vue/.js/.sql`）与命令生效，文档与 JSON 载荷里描述红线不拦；Windows 上走 Git Bash，脚本用纯标准库 Python。

## 结课验收清单（对着打勾）

- [ ] 能复述 10 条硬规则、5 个子代理角色、当前阶段该读哪份文档
- [x] 页面 ≤5、业务表 ≤6，每个页面有业务动作，至少一处真实写操作（D5：**恰好 5 个业务路由页面**；D6b 应要求放开「≤5」自锁，新增 **1 个仅 ADMIN 可见的用户管理页**，导航与登录落地按角色差异化；业务表仍 6 张）
- [x] 登录注册 + 3 套业务 CRUD；重启后数据仍在；非法输入被拒；未登录访问被拒（D2 实测 64/64 冒烟 + 重启持久化核对）
- [x] 5 个智能体（A1–A5）各有流程图，节点作用标注清楚，视频里逐个讲（D4：5 张 SVG 共 43 节点 + `docs/项目文档/08-D4-智能体流程图节点说明.md`）
- [x] MCP：mcp SDK 建 server、LangChain API 建 client；至少 1 个 RAG + 1 个业务库工具（D4 复跑：server 自测 17/17、client 5/5，运行记录实测 `doc_search=7` / 业务库工具 9 次）
- [x] 每条影响项可回链依据出处；阈值往「多列」偏；人工确认点在提交会签之前（D4 实测 12 条 confirmed 影响项依据全非空；未确认闸门停 draft；漏列与无依据均被拒）
- [x] 三类红线调用被 `PreToolUse` 拦截（工具未执行），另有高危结构变更拦截（护栏自测 9/9，含 `RENAME TABLE`）
- [x] 新规则进入 skill、当日日志有 append 记录、同任务复跑通过（已跑**七轮**反馈循环，第 7 轮见 `docs/项目文档/11-D6-验收与评估记录.md` 第 3 节）
- [x] 90 秒演示路径本机走通（D5：`docs/d5_e2e.py` **PASS 37 / FAIL 0**；逐秒脚本见 `docs/项目文档/10-D5-90秒演示路径.md`）
- [x] 角色差异化在 UI 上可见（D6b：管理员专属「用户管理」页 + 按角色落地工作台 + 导航按角色显隐；业务数据跨角色共享属正确设计——详见 `docs/项目文档/12-D6b-角色差异化与用户管理.md`）
- [x] 评估三行数字均为实测（D6：召回率——检索 recall@5 **13/13=100%**、端到端 BOM 对象 **4/4=100%** / 依据文档 **1/7=14%**（瓶颈在 A3 查询构造，已归因）；编制时长口径+实测；会签轮次 99×1轮 + 8×2轮。见 `docs/项目文档/11-D6-验收与评估记录.md` 第 4 节）
- [x] 交付：源码仓库 + harness md + 逐字稿 + 讲解视频 + git 日志（D7：`docs/项目文档/13-D7-逐字稿.md` 3 分钟主稿+完整稿；`docs/video/ecn_radar_explainer.mp4` 4:04 本地配音讲解片；`docs/项目文档/15-D7-git日志与交付清单.md`）
- [x] 演示库干净、编号规整（D7 收尾：186 张测试残留单 + 52 测试账号迁归档库，演示库只留 7 张规整编号演示单 + 5 演示账号，状态覆盖 draft→published 五态；验收跑脏后 `uv run python docs/build_demo_data.py --reset` 一键恢复。详见 `docs/项目文档/16-D7-演示库清理与数据隔离.md`）

> 阶段状态：D1 定题与两张卡、D2 建表 + 后端、D3 Chroma / RAG / MCP server / LangChain client、**
> D4 五个智能体 + 本地 Qwen + 人工确认闸门 + 5 张流程图**、
> **D5 Vue3 五个页面 + `/docs/search` 真实 MCP RAG + 依据回链 + 台账换版展示 + 90 秒演示路径**、
> **D6 逐条手动验收 + 召回率评估 + 前端云控制台视觉改版（参考智矿云 / 甘谷云路）** 均已完成；
> **D6b 删冗余登录入口 + 管理员专属用户管理页 + 按角色落地工作台与导航显隐 + 解释「为何分角色」** 已完成；
> **D7 逐字稿（3 分钟主稿+完整稿）+ 本地配音讲解视频（4:04）+ git 日志与交付清单** 已完成，交付清单全勾。
> 详见 `docs/项目文档/05-D2-验收记录.md`、`docs/项目文档/06-D3-验收记录.md`、`docs/项目文档/07-D4-验收记录.md`、`docs/项目文档/08-D4-智能体流程图节点说明.md`、
> `docs/项目文档/09-D5-验收记录.md`、`docs/项目文档/10-D5-90秒演示路径.md`、`docs/项目文档/11-D6-验收与评估记录.md`、`docs/项目文档/12-D6b-角色差异化与用户管理.md`、
> `docs/项目文档/13-D7-逐字稿.md`、`docs/项目文档/14-D7-讲解视频说明.md`、`docs/项目文档/15-D7-git日志与交付清单.md`、`docs/项目文档/16-D7-演示库清理与数据隔离.md`。
