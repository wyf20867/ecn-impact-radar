# MEMORY.md — ECN 影响雷达项目长期记忆

> 项目级长期口径；逐日明细见同目录 `YYYY-MM-DD.md`（append-only）。2026-11-17 精简去重，历史细节以日志为准。

## 选题与红线（勿改）

- B1 汽车零部件 Tier1｜ECN 工艺变更影响范围核对；题面变更说明＝无；周期 D1–D7（已完成）。效力：`实战项目要求.md` > B1 题面 > 建议；事实源 `requirements.md`。
- 5 智能体 A1 ECN 解析 / A2 BOM 邻域 / A3 文档检索 / A4 清单合并 / A5 会签台账，共用 ≤6 张表与同一批 MCP 工具。
- 红线：不自动发布到车间、不改 PLM BOM、安全件必须质量部本人签、只在工厂内网；**漏列不可接受、误列可接受**；历史 980 组清单有漏项不得当标准答案；禁止升维成平台/系统/中台/通用助手，禁止降为问答框；UI 模块名与侧栏标题不得出现「系统/平台/中台」。
- 价值口径：编制 98~140 人时/月，占工艺部 2464 人时仅 4%~5.7%，**不是人力瓶颈**；价值讲漏列风险（去年 2 次约 11 万）、经验不可复制、会签留痕，不讲「省人力/提效 X%」；**验收主指标＝召回率**。题面 3.5h/11 万是甲方估计，不是自测成果。
- D1 12 问口径：1A 2A 3A 4A 5B 6A 7B 8A 9A 10A 11A 12A；第 4 题仅会签人本人可改、管理员不可代签；第 5 题 BOM 节点+作业指导书必列；第 11 题 3.5h＝纯编制不含会签等待。完整口径见 `requirements.md` 第 9 节。
- 必列粒度：BOM_NODE + WORK_INSTRUCTION 在**整份清单各至少 1 条**，非每条必填；工序卡/检具可选。
- UI 提示：界面**不留常驻提示条/横幅**，只在出错时弹 toast；红线④无「界面常驻标注」要求。

## 环境与工程约定

- MySQL 8.0.33（`D:/mysql-8.0.33-winx64`）；Python 固定 3.12（uv 托管 3.12.14）；FastAPI + Vue3/TS + Element Plus + MySQL + Chroma + LangChain + MCP SDK。
- 业务库唯一名 `ecn_radar`；连接串唯一来源 `db_schema.sql` / `backend/app/config.py` / `backend/.env.example`。锁定 6 张表，不轻易加列。
- 依赖 `pyproject.toml` + `uv.lock`；`.gitignore` 忽略 `.venv`/`.env`，但 `uv.lock`、`.workbuddy/` 必须提交。
- 启动：后端 `./.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`（`uv run uvicorn` 曾报 127，改用 venv python）；前端 `npm run dev -- --host 127.0.0.1 --port 5173`。
- Harness 六落点：`AGENTS.md`+规范、子代理分工表、本目录记忆、`.workbuddy/settings.json`+`hooks/guard_ecn_redline.py`、`skills/ecn-impact-audit/SKILL.md`、技能状态标注。
- **不要再自作主张生成过程文档/复查报告，新增 md 先问用户**；关键实测数字已内联 README。
- **Git push 必须先问用户并得到明确同意**：2026-11-19 用户明确指出未授权推送不可接受；提交可以本地做，但推送前必须确认。

## 关键不变量（按阶段压缩）

- **数据/状态（D2/D7e）**：统一 `{code,msg,data}` + JWT；`signoff` append-only 留痕，确认/驳回只 INSERT，`pending→signed` 要四方各有最新 approved；**撤回确认（withdraw）只撤本人那栏、主单保持 pending（signed 时回 pending），不改影响清单、不要求工艺员重交；真正驳回（reject）才整单回 draft；工艺员「撤回提交」＝整单退回影响项核对页改清单，不管有无签字（双确认），旧签字按最后一次「提交会签」时间点自动失效；logged/published 锁定**；有 signoff/change_log 的 ECN 禁止物理删除。依据出处＝`evidence_file`+`evidence_page` 均非空，BOM 行号只作补充；写操作限工艺员，管理员不得代会签。编制时长＝`ecn.created_at`→首条 `提交会签` 的 change_log 时间，不含会签等待。1008（缺质量签）只在规则级验证，HTTP 闭环不可达。
- **MCP/RAG（D3）**：`mcp_server/` 5 tools（BOM 邻域 / doc 检索 / 影响项写 / 会签 / 变更日志）；离线 bigram 哈希向量，不下载模型、无语义泛化，11 份模拟文档按页切块入 Chroma + `doc_index`。BOM_NODE 候选 `evidence_ready=False`，须 A3 补 file+page 后 A4 才进清单。LangChain 新版适配器用 `client.session()`。
- **模型（D4）**：Ollama `qwen3.5:2b` + `ChatOllama`（`reasoning=False`、`num_predict=128`、超时 90s）；模型只抽取与解释，校验/状态/安全件/确认闸门/签字人全由 `backend/app/rules.py` 等确定性规则决定，关键字段规则优先。安全件质量签是进入 `logged` 的**必要条件不是排他条件**，工具层不得因 safety_flag 拒绝其他角色会签，硬校验在 `assert_quality_sign_for_logged`。人工确认闸门在提交会签前，默认拒绝；发布仅显式 publish + 真人触发。
- **前后端链路（D5/D6）**：5 路由 `/login /ecn /impact /signoff /changelog`（后加 `/users`，ADMIN 专属）。`/docs/search` 经 MCP 协议调 `doc_search`，失败 503 不降级不伪造；`/docs/preview` 按 file+page 查原文，人工回填 `PUT /impact-items/{id}`。字段非空≠依据可回链，演示文件名须与 `mcp_server/corpus/docs_data.py` 一致。提交会签与人工发布均二次确认。vite dev proxy 每条前缀必须 `bypass`（Accept 含 text/html → `/index.html`），否则 `/ecn` 页面导航被代理劫持成裸 JSON。**2026-11-17 补 `/audit` 前缀**：用户管理页调 `/audit/history`，漏配时 SPA 兜底回 HTML 200，前端解析失败弹「请求失败（HTTP 200）」。
- **角色（D6b/D7e）**：业务数据跨角色共享是对的，差异在权责（写 ECN / 签 / 发布 / 管账号）；ADMIN 登录落 `/users`、会签角色落 `/signoff`、默认 `/ecn`；导航按角色显隐。sys_user 未加启用位。发布后质量 / 采购 / 车间各有一次跟进留痕（复用 change_log，动作按角色固定：质量换版确认 / 采购供应商通知 / 车间换版完成），否则除会签外无事可做。
- **演示库（D7）**：规整 23 张单（0001..0004 + 0101..0119，五态）+ 5 内置演示账号（当前库另有用户自建账号）；测试残留已迁 `ecn_radar_testarchive`（备份 `D:/_ECN演示库清理备份_20261116/db_dump/`）。**演示/验收前必跑 `uv run python docs/build_demo_data.py --reset`**。依据原文现有可打开 PDF：`docs/assets/pdfs/` 为固定语料生成件，`real/` 为 12 份公开真实案例（NHTSA / GPO / 中国政府网 / 市场监管总局 / 国家能源局，含召回条例与实施办法、三包规定、汽车召回用户指南、OTA 指南与附件、电动汽车安全指南等；URL 写在 `docs_data.py` 的 `source_url`）；`mcp_server/ingest.py` 幂等入库。讲解视频与 D7 逐字稿属于交付物（飞书《06-学生项目验收标准》2.1 第 5 条要求单独提交）。**2026-11-20 更正**：此前记忆写「按用户要求移除、不再作为交付物」是错误记录——用户并未要求删除；文件于 11-19 提交 `3701f7a` 被删，已从 `88bcebe` 恢复到工作区（`docs/assets/video/` 含 ecn_radar_explainer.mp4 18MB + 6 段 mp3 + build_video.py；`docs/项目文档/13-D7-逐字稿.md`）。曾误判断言 `docs/项目文档/` 的 17 份 D1–D7 编号文档（00–16）是交付物并从 `72391a5^` 全部恢复、还新建了 `00-交付物总览.md`；**经用户指正，这 16 份编号文档与总览并非飞书链接 2.1 明列交付物，属污染目录，已于 11-20 全部删除撤销**。`docs/项目文档/` 只保留链接明确要求的 `13-D7-逐字稿.md`。教训：不得依据"历史上有过"就自行判断为交付物并恢复，交付物范围只认链接/requirements 明文。根目录只留 AGENTS/README/requirements/db_schema/api_spec，另加 `LICENSE`（MIT）。恢复的逐字稿/视频仍未提交，待用户拍板（推送前须再次确认）。
- **视觉（D7b）**：`frontend/src/theme.css` 是设计系统 v2 唯一源；卡片 10px 圆角双段柔阴影，表格只留横向分割线，标签浅底同色字无描边 6px 圆角；基元 `.kv/.meta-grid/.role-tile/.empty-state/.row-actions/.panel`；窄屏用 `useCompact.ts` 隐藏次要列。顶栏「服务正常」，登录页「账号登录/登录」。用户管理页＝同卡「用户管理 / 操作日志」两页签，日志仍写「仅在当前浏览器留痕」。
- **用户 ID / 列表顺序（D7c，2026-11-17，用户多次纠正后定稿）**：界面「ID」是**表格行号**（`el-table-column type="index"` + `indexMethod` 分页序号），固定在左边、永远 1..n；**按角色（类型）分组排序时动人不动 ID**。内部 `sys_user.id` 不展示，仅用于编辑/删除请求，且不可改；`_next_user_id()` 显式分配 `max(id)+1`（register/create_user/seed 一致），IntegrityError→409；编辑弹窗不放 ID，PUT 无 id 字段。备份 `D:/_ECN用户ID重排备份/sys_user_before_reid.sql`。库表 AUTO_INCREMENT 仍 10112 被护栏挡住未 ALTER；显式分配下不影响使用，若要压回需人工确认。

## 实测数字（均已内联 README）

HTTP 冒烟 69/69；护栏 9/9；规则 3/3；MCP 17/17、client 5/5；D4 含模型 19/19、纯规则 18/18；D5 e2e 37/37；D6 干净演示库实测：检索 recall@5 13/13=100%、页码精确率 13/13=100%、BOM 对象召回 4/4、依据文档召回 7/7=100%、边界样本 3/3（原 1/7=14% 已由 A3 多意图 query + top_k 融合 + 类型前缀分配 + 边界候选槽修复）；干净库会签轮次 6 份已提交 ECN 均 1 轮；注入漏项检出率 5/5=100%（A3 修复后原漏检的作业指导书换版与通用 SOP 均命中）；机器编制耗时 0.0s vs 人工 3.5h（甲方估计）。反馈循环累计七轮，细节见 `SKILL.md`。

## 交付物

源码仓库 + harness + LICENSE + git 日志 + 5 张智能体流程图 + D7 逐字稿与讲解视频（2026-11-20 已从 `88bcebe` 恢复到工作区，待提交）；D1–D7 全部交付完毕。
