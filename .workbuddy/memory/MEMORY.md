# MEMORY.md — ECN 影响雷达项目长期记忆

> 项目级长期口径，append-only 的每日日志见同目录 `YYYY-MM-DD.md`。

## 定题与口径（2026-11-12 已锁定）

- 选题：**B1 汽车零部件 Tier1｜ECN 工艺变更影响范围核对**；15 题中保留 1 题。
- **题面变更说明＝无**：不缩小范围、不改数字、不换行业。
- 周期：**7 天（D1–D7）**，《01》四周 W0–W4 计划仅作参考。
- 效力层级：`实战项目要求.md` > `01-行业需求方案集.md` B1 题面 > 选题建议；事实源为 `00-要求对照与执行口径.md`。
- 5 个智能体按 A1–A5 划分（ECN 解析 / BOM 邻域 / 文档检索 / 清单合并 / 会签台账），共用 ≤6 张表与同一批 MCP 工具。
- 8 个访谈问题（含题面四问共 12 问）**暂缓**，由本人拍板，AI 不得代填；进入 D1 时逐问带选项过一遍。

## 不可动摇的业务红线（B1 题面第 6 节）

- 不得自动发布变更到车间；不得改写 PLM 里的 BOM；安全件必须质量部人工签；系统只在工厂内网。
- 错误容忍：**漏列不可接受、误列可以接受** → 阈值往多列偏，人工确认点在提交会签之前。
- 历史 980 组影响清单有漏项，**不得当标准答案**。
- 项目边界：禁止升维成平台 / 中台 / 通用助手，禁止降成纯问答框；缩小颗粒度可以，删业务动作不行。
- **价值口径（D1 自洽性检验结论，勿改）**：ECN 编制月工时 98~140 人时 vs 工艺部 2464 人时，占比仅 4.0%~5.7%，**不是人力瓶颈**。项目价值不能写「省人力 / 提效 X%」，须讲漏列风险（去年 2 次约 11 万）、老工艺员经验不可复制、会签留痕；**验收主指标为召回率**，编制时长与会签轮次为辅助。
- D1 12 问口径：1A 2A 3A 4A 5B 6A 7B 8A 9A 10A 11A 12A（全按建议）。第 4 题为「仅会签人本人可改、管理员不可代改」；第 5 题 BOM 节点 + 作业指导书必须列；第 11 题 3.5 小时＝纯编制不含会签等待。完整口径见 `requirements.md` 第 9 节。

## 环境

- MySQL 8.0.33 已装（`D:/mysql-8.0.33-winx64`，在 PATH）；Docker 可用。
- 系统 Python 3.15.0，但本项目固定 **Python 3.12**（`D:/Python312` 或 uv 托管 3.12.14），用 `uv venv --python 3.12`。
- `mcp` / `fastapi` / `sqlalchemy` 已装；`chromadb` / `langchain` 到 D3 若未装，由 AI 安装（本人已授权）。
- 技术栈：FastAPI + Vue3/TS + Element Plus + MySQL + Chroma + LangChain + MCP SDK + git。

## Harness 六大组件落点

① `AGENTS.md` + 三份规范文档　② `AGENTS.md` 子代理分工表　③ 本目录 MEMORY.md + 日志
④ `.workbuddy/settings.json` + `hooks/guard_ecn_redline.py`　⑤ `skills/ecn-impact-audit/SKILL.md` + 复跑
⑥ skills 一技能一目录、标注在用 / 合并 / 下线

## D2 已落地（2026-11-12，实测）

- **业务库 `ecn_radar`（2026-11-13 改回原名）**：D2 曾临时用 `ecn_radar_b1` 避险；本人拍板清理旧项目后，用原子 `RENAME TABLE` 把旧库 12 张表移到 `ecn_radar_archive`（数据 3 ECN / 21 影响项原样保留），再把本项目 6 张表连同数据迁入 `ecn_radar`，全程可逆、无物理删除。备份：mysqldump 双份在 `D:/_ECN旧项目备份_20261113/db_dump/`，旧项目文件移入同目录 `workspace_old/`。连接串唯一来源仍为 `db_schema.sql` / `backend/app/config.py` / `backend/.env.example` 三处，均为 `ecn_radar`。空库 `ecn_radar_b1` 与归档库 `ecn_radar_archive` 仍在 MySQL 中，彻底销毁需本人手工执行不可逆删除。
- 依赖用 `pyproject.toml` + `uv.lock`（`uv sync`），Python 3.12.14；`.gitignore` 忽略 `.venv` / `.env`，但 `uv.lock` 与 `.workbuddy/` 必须提交。
- 6 张表已建成；后端登录注册 + 4 套 CRUD + 统一 `{code,msg,data}` + JWT 鉴权已跑通；D2 实测：HTTP 冒烟 64/64、护栏自测 8/8、规则级 3/3、seed 幂等、重启持久化、完整闭环到人工发布。详见 `05-D2-验收记录.md`。
- **`signoff` 是 append-only 留痕表**：每次确认 / 驳回 INSERT 新行，不得 UPDATE 覆盖；`pending→signed` 必须四方各有最新一条 approved；存在 signoff / change_log 留痕的 ECN 禁止物理删除。
- **依据出处唯一口径**：`evidence_file` + `evidence_page` 均非空（D1 第 1/6 问 A），BOM 行号仅补充定位；写操作限工艺员；管理员一律不得代会签。
- **第 11 问 A 取数点**：编制时长 = `ecn.created_at` → `change_log` 中最早一条 `action=提交会签` 的 `created_at`，不含会签等待；D6 评估按此取数。
- 1008（缺质量签）在正常 HTTP 闭环不可达，是防假签的第二道防线，由 `backend/tests_rules.py` 规则级验证；会签顺序为软校验，强约束留给 D4。
- 反馈循环已跑两轮（首轮钩子正则漏检、第二轮 43/43 全绿仍查出 4 严重缺陷），结论「运行期绿灯 ≠ 口径正确」是视频讲解素材。
- **旧实现线已清理（2026-11-13 本人拍板「删除」）**：`frontend/`（13263 文件）、`mcp/`、`deploy/`、`harness/`、`scripts/`、`data/`、`logs/`、`tests/`、`.tmp/`、两份 `B1-...` 文档、`uvicorn.log` 全部移出工作区，存于 `D:/_ECN旧项目备份_20261113/workspace_old/`（未物理删除，可恢复）。D3 起按 `api_spec.md` 从零实现前端与 MCP，不复用旧代码。

## D3 已落地（2026-11-13，实测）

- 依赖：`chromadb 1.5.9` / `langchain 1.5.0` / `langchain-mcp-adapters` / `mcp`（FastMCP）。
- `mcp_server/`：独立 stdio MCP server，5 个 tools（`bom_neighborhood_query` / `doc_search` / `impact_item_write` / `signoff_submit` / `change_log_write`）；离线字符 bigram 哈希向量，**不下载任何模型**（工厂内网可复现，但只做字面匹配、无语义泛化）；11 份固定模拟文档按页切块入 Chroma + `doc_index`，chunk_id 幂等。
- `agent/mcp_client.py`：LangChain `MultiServerMCPClient` + `load_mcp_tools`；新版适配器用 `client.session()`，不能把 client 本身当上下文管理器。
- 实测：server 自测 **15/15**、LangChain client **5/5**；`doc_search` 每条命中带 `file_name` + `page`；写操作事务回滚不污染业务库。详见 `06-D3-验收记录.md`。
- **口径勿改**：BOM 行号不能当依据出处；BOM_NODE 候选 `evidence_ready=False`，须 A3 用 `doc_search` 补齐文件 + 页码后 A4 才能进待签清单。召回优先（漏列不可接受、误列可接受）。
- 后端 `GET /docs/search` 仍是 D2 占位，工具链接入后端留 D4/D5；5 个智能体编排与流程图属 D4。

## 交付物

源码仓库 + harness md + 项目逐字稿 + 讲解视频 + git 日志 + 5 张智能体流程图。
