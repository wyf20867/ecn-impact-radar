# ECN 影响雷达 — D2 后端（FastAPI）

登录注册、统一返回、JWT 鉴权、三套以上完整 CRUD，以及验收 F-05 的服务端强制业务约束。
本目录只包含后端代码；前端、MCP server、向量库由其它子代理负责。

> 全部演示数据均为「本地复现用模拟数据」，与甲方真实数据无关。

## 1. 目录结构

```
backend/
  .env.example          # 环境变量样例（复制为 .env 后按需修改）
  app/
    main.py             # 应用装配、全局异常处理、/health
    config.py           # pydantic-settings 配置
    database.py         # SQLAlchemy 2.x engine / session / Base（不自动建表）
    models.py           # 6 张 ORM 模型（字段/类型对齐 harness 目录 .workbuddy/specs/db_schema.sql）
    schemas.py          # Pydantic V2 入参 / 出参 / 统一返回外壳
    errors.py           # BizError + 错误码 + 全局异常处理器
    security.py         # bcrypt 哈希 + PyJWT 签发 / 校验
    constants.py        # 角色 / 状态机 / 对象类型 / 错误码常量
    rules.py            # 可复用业务规则（F-05 强制点集中在此）
    deps.py             # 鉴权依赖 get_current_user
    mcp_bridge.py       # D5：经 MCP 协议调用 doc_search（RAG / Chroma）
    routers/
      auth.py           # /auth/*
      ecn.py            # /ecn、/ecn/{id}/submit、/ecn/{id}/publish
      impact_items.py   # /impact-items
      signoffs.py       # /signoffs
      change_logs.py    # /change-logs
      docs.py           # /docs/search（真实 MCP RAG）、/docs/preview（依据原文预览）
  seed.py               # 幂等演示数据
  init_db.py            # 【禁用】不再建表，仅打印提示后退出
  tests_smoke.py        # HTTP 冒烟脚本（需启动服务）
  tests_rules.py        # 规则级 1008 验证（真实 session + 事务回滚，无需 HTTP 服务）
  README.md             # 本文件
```

## 2. 启动方式

环境已就绪（项目根 `.venv`，Python 3.12），运行一律用 `uv run` 前缀，无需重复安装依赖。

从 `backend/` 目录启动：

```bash
cd backend
uv run uvicorn app.main:app --reload --port 8000
```

或从项目根启动（等效）：

```bash
uv run uvicorn app.main:app --app-dir backend --reload --port 8000
```

- Swagger 文档：`http://127.0.0.1:8000/docs`，OpenAPI：`/openapi.json`。
- 健康检查：`GET http://127.0.0.1:8000/health`。

其它脚本：

```bash
uv run python mcp_server/ingest.py     # 幂等：固定模拟语料入 doc_index + Chroma（D5 检索前必跑）
uv run python backend/seed.py          # 幂等插入演示数据（建议先跑）
uv run python backend/tests_smoke.py   # 对已启动服务跑 HTTP 冒烟
uv run python backend/tests_rules.py   # 规则级 1008 验证（连库、事务回滚，不需启动服务）
```

> **警示：不要用 `backend/init_db.py` 建表。** 该脚本已禁用建表，只打印提示并退出；
> 6 张业务表一律由 harness 目录 `.workbuddy/specs/db_schema.sql`（业务库 `ecn_radar`）建立。
> `main.py` 启动时不建表、不改动表结构；任何删表 / 改表 / 清表之类的结构变更，
> 须先输出 SQL 脚本并人工确认，后端不会自动执行。

## 3. 环境变量

复制 `.env.example` 为 `backend/.env` 后按需修改；不配置时使用下面的本地开发默认值。

| 变量 | 含义 | 本地默认值 |
| - | - | - |
| `DB_URL` | MySQL 连接串（本项目业务库） | `mysql+pymysql://root:root@127.0.0.1:3306/ecn_radar?charset=utf8mb4` |
| `JWT_SECRET` | JWT 签名密钥 | `local-dev-only-please-change-me`（本地占位，部署必须覆盖） |
| `JWT_EXPIRE_MINUTES` | token 有效期（分钟） | `1440` |
| `TZ` | 业务时区 | `Asia/Shanghai` |

> 2026-11-13 已按本人拍板清理同名旧项目残留：旧库 12 张表及数据整体移入归档库 `ecn_radar_archive` 并双份备份，
> 业务库改回 `ecn_radar`，`.workbuddy/specs/db_schema.sql` / `config.py` / `.env.example` 三处连接串已核对一致。

真实密钥不写死在代码里，只通过环境变量 / `.env` 注入。

## 4. 统一返回与错误码

所有接口（含异常）一律返回：

```json
{"code": 0, "msg": "ok", "data": {}}
```

分页接口统一：

```json
{"code": 0, "msg": "ok", "data": {"items": [], "total": 0, "page": 1, "page_size": 20}}
```

全局异常处理器把 `BizError`、Pydantic V2 校验失败、Starlette `HTTPException`、兜底异常
全部收敛成 `{code, msg, data}` 格式，并配合合理的 HTTP 状态码。

| code | 含义 | 典型 HTTP |
| - | - | - |
| 0 | 成功 | 200 |
| 1001 | 未登录 / 登录失效 | 401 |
| 1002 | 无权限 / 越权 | 403 |
| 1003 | 参数非法（Pydantic 校验失败 / 约束冲突） | 400 / 422 |
| 1004 | 不存在（404 / 405 方法不允许归此码，不再误用 1003） | 404 |
| 1005 | 状态非法（非法跃迁、带留痕禁止删除等） | 409 |
| 1006 | 唯一冲突 | 409 |
| 1007 | 缺依据出处 | 422 |
| 1008 | 缺质量签 | 409 |
| 1500 | 服务内部错误（兜底 500 专用码，不复用 1003） | 500 |

## 5. 鉴权

- 用 `HTTPBearer` 读取 `Authorization: Bearer <token>`，`get_current_user` 还原当前用户。
- 免登录接口：`POST /auth/register`、`POST /auth/login`、`GET /health`、
  `/docs`、`/openapi.json`（OpenAPI）。其余接口全部 `Depends` 当前用户。
- 未登录 / token 无效 → 401（1001）；越权 → 403（1002）。
- 角色枚举：`ENGINEER` 工艺员 / `QUALITY` 质量 / `PURCHASE` 采购 /
  `WORKSHOP` 车间 / `ADMIN` 管理员。注册接口禁止创建 `ADMIN`。
- **写操作角色门禁（G1）**：`require_engineer`（`app/deps.py`）限定 ECN 增删改、
  影响项增删改、`submit` / `publish`、`POST /change-logs` 仅工艺员可写；
  其余角色只读 + 会签，管理员也不获得写权。会签 `POST /signoffs` 不经此门禁，
  由各角色签自己那一栏。

## 6. 接口速查

| 方法 | 路径 | 说明 | 登录 |
| - | - | - | - |
| POST | `/auth/register` | 注册（bcrypt 哈希，禁注册管理员） | 否 |
| POST | `/auth/login` | 登录，返回 JWT | 否 |
| GET | `/auth/me` | 当前用户 | 是 |
| GET | `/health` | 健康检查 | 否 |
| GET | `/ecn` | 列表（分页 + `part_no` / `status` 筛选） | 是 |
| POST | `/ecn` | 新增 | 是 |
| GET | `/ecn/{id}` | 详情 | 是 |
| PUT | `/ecn/{id}` | 修改要点（不含状态 / 编号） | 是 |
| DELETE | `/ecn/{id}` | 删除（仅草稿态） | 是 |
| POST | `/ecn/{id}/submit` | 提交会签 `draft → pending` | 是 |
| POST | `/ecn/{id}/publish` | 人工发布 `logged → published` | 是 |
| GET | `/impact-items?ecn_id=` | 影响项列表（分页） | 是 |
| POST | `/impact-items` | 新增影响项 | 是 |
| PUT | `/impact-items/{id}` | 修改影响项 | 是 |
| DELETE | `/impact-items/{id}` | 删除影响项 | 是 |
| GET | `/signoffs?ecn_id=` | 会签记录（分页） | 是 |
| POST | `/signoffs` | 确认 / 驳回（`action=approve\|reject`） | 是 |
| GET | `/change-logs?ecn_id=` | 台账列表（分页） | 是 |
| POST | `/change-logs` | 登记台账 `signed → logged` | 是 |
| GET | `/docs/search?q=&part_no=&top_k=` | D5 真实 RAG：经 MCP 协议调 `doc_search`，返回带文件 + 页码的命中 | 是 |
| GET | `/docs/preview?file_name=&page=` | 依据原文预览（本地复现用固定模拟文本），只读校验 `doc_index` 登记 | 是 |

> 写操作（`POST` / `PUT` / `DELETE` 的 ECN / 影响项、`submit`、`publish`、登记台账）
> 仅工艺员可调用，其余角色调用返回 403 / 1002（见第 5 节 G1）。

## 7. 演示账号与数据

`uv run python backend/seed.py` 幂等执行，重复运行不重复插入、不报唯一键错。
统一演示口令：`demo123456`（仅本地复现用）。

| 账号 | 角色 | 用途 |
| - | - | - |
| `engineer1` | 工艺员 | 录入 / 增删改 / 提交会签 / 登记台账 / 发布 |
| `quality1` | 质量 | 质量会签、驳回演示 |
| `purchase1` | 采购 | 会签 |
| `workshop1` | 车间 | 会签 |
| `admin1` | 管理员 | 演示「管理员不可代签」 |

三份 ECN（均为本地复现用模拟数据）：

| 编号 | 类型 | 初始状态 | 演示点 |
| - | - | - | - |
| `ECN-2026-0101` | 普通件 | `draft` | 从录入、提交、会签到台账、发布的完整闭环 |
| `ECN-2026-0102` | 安全件 `safety_flag=1` | `pending` | 仅 1 条待签占位，演示四方齐签前不进入 `signed`；1008 兜底防线由 `tests_rules.py` 规则级验证 |
| `ECN-2026-0103` | 会签驳回 | `pending` | 质量驳回后主单回 `draft`、清单回到可编辑 |

每份 ECN 都带「带依据出处」的影响项（文件名 + 页码），并含 BOM 节点与作业指导书两类必列项。
seed 预置的 `signoff` 均为 `status=pending` 占位行，按 S1 口径视为「尚未签」，不计入有效会签。

## 8. 哪些约束在服务端强制（重点）

以下全部由代码强制，不是只写在文档里：

1. **`ecn_no` 唯一**：新增先查后插，并兜底捕获唯一键冲突 → 409 / 1006。
2. **状态机非法跃迁拒绝**：`draft → pending → signed → logged → published`，
   `assert_transition` 用常量表校验，`submit` / `publish` / 会签 / 台账均走它；
   非法跃迁 → 409 / 1005。发布只能从 `logged` 触发。
3. **驳回回流**：会签驳回时 `pending → draft`，并把该单影响清单状态改回 `draft`
   （清单回到可编辑，对应 D1 第 9 问 A）。
4. **影响项进入 `confirmed` 前必须有依据出处**（D1 第 1 / 6 问 A）：
   `submit` 时逐条校验，缺依据 → 422 / 1007；无依据的项不得进入待签清单。
   草稿态允许暂存无依据项（对应「人工确认点放在提交会签之前」），提交时统一拦截。
5. **必列影响对象类型**（D1 第 5 问 B）：`submit` 时校验至少一条 `BOM_NODE`
   与一条 `WORK_INSTRUCTION`，缺一拒绝 → 422 / 1003（对应「去年两次漏列作业指导书」事故）。
6. **安全件质量签强制**（G3）：`safety_flag=1` 的 ECN 登记台账 / 进入 `logged` 前，
   质量角色「最新一条非 pending 会签」必须为 `approved`，且 `approver` 非空、
   在 `sys_user` 中真实存在且角色为 `QUALITY`；否则 → 409 / 1008。
   防止绕过路由直接入库的假签记录。
7. **会签留痕不可变，签字人必须本人**（D1 第 4 问 A，S2 重新表述）：
   每次确认 / 驳回都 INSERT 一条新的 `Signoff`（append-only），绝不改写历史行，
   `approver` 落库为当前登录用户本人、`signed_at` 记动作时间；`ADMIN` 与跨角色
   一律 403。多轮驳回的 `rejected` 因此完整保留，可据 `.workbuddy/specs/db_schema.md` 第 6 节
   统计「会签往返轮次 = rejected 次数 + 1」。
8. **会签顺序软校验**（D1 第 9 问 A）：工艺 → 质量 → 采购 → 车间。
   D2 返回顺序提示但不阻断；顺序的强约束由 D4 智能体强化；安全件质量签为硬约束（见第 6 条）。
9. **影响清单编辑窗口**：仅 ECN 草稿态可增删改影响项，提交后清单锁定 → 409 / 1005，
   保证人工确认点在提交之前、会签对象不被篡改。
10. **状态不可被通用修改接口绕过**：`PUT /ecn/{id}` 不含 `status` / `ecn_no`，
    `PUT /impact-items/{id}` 不含 `status`；状态只由专门动作按状态机流转。
11. **统一返回与校验**：Pydantic V2 校验失败也转成 1003 / 422 的统一格式。
12. **四方齐签才进入 signed**（S1）：`pending → signed` 必须对
    `SIGNOFF_ORDER`（工艺 → 质量 → 采购 → 车间）每个角色逐一校验其最新一条
    非 pending 会签为 `approved`；任一角色缺记录或非 approved 都保持 `pending`，
    并在 `hint.pending_roles` 列出待签角色。seed 预置的 `status=pending` 占位行
    视为「尚未签」，不计入有效会签。
13. **带留痕的 draft 不可物理删除**（S3）：只要该 ECN 存在任何 `Signoff` 或
    `ChangeLog`，`DELETE /ecn/{id}` 一律 409 / 1005；仅从未提交过、无任何留痕的
    纯草稿可删。驳回回流后的会签意见 / 驳回理由因此不会丢。
14. **写操作角色门禁**（G1）：见第 5 节，仅工艺员可写，其余角色只读 + 会签。
15. **显式 null 不触发 500**（G2）：`PUT` 更新用 `exclude_none` 忽略显式 null，
    并捕获 `IntegrityError` 转 1003 / 422；兜底 500 用专用码 1500。
16. **口令按字节校验**（T3）：注册口令超过 72 字节（中文等多字节字符）在 schema
    层即被 1003 / 422 挡下，不冒泡成 500。
17. **首次 pending 时间戳**（D1 第 11 问 A）：`submit` 时记一条
    `ChangeLog(action=提交会签)`，用其 `created_at` 取 `ecn.created_at → 首次 pending`
    的纯编制时长，避免把会签等待计入 3.5h、且不依赖会被覆盖的 `ecn.updated_at`。

### 红线（自然语言描述）

- **禁止自动发布到车间**：发布只能由登录用户显式调用发布接口触发；
  系统内没有任何定时或后台触发点，也没有指向外部系统的写路径。
- **不得改写 PLM 里的 BOM**：PLM 导出数据只读引用，后端不提供任何写入 PLM 的能力。
- **安全件不得代签**：安全件必须由质量部本人会签，管理员与系统都不能代签
  （第 6、7 条在服务端强制）。
- 系统只在工厂内网使用，本地仅为复现环境，不对外发送数据。

## 9. 状态机与触发点

| 跃迁 | 触发动作 | 附带校验 |
| - | - | - |
| `draft → pending` | `POST /ecn/{id}/submit` | 逐条依据 + 必列类型（1007 / 1003）；清单 `draft → confirmed` |
| `pending → signed` | `POST /signoffs` 确认，四方（工艺 / 质量 / 采购 / 车间）各自最新一条有效会签均为 `approved` | 每次会签 append-only 留痕；`hint` 列出待签角色；清单 `confirmed → signed` |
| `pending → draft` | `POST /signoffs` 驳回 | 清单 `confirmed / signed → draft`（回到可编辑） |
| `signed → logged` | `POST /change-logs` 登记台账 | 安全件质量签（1008） |
| `logged → published` | `POST /ecn/{id}/publish` 人工发布 | 仅登录用户显式调用 |

## 10. ORM 与 DDL 对齐清单（已核对 `.workbuddy/specs/db_schema.sql`）

字段类型 / 长度 / 默认值 / 约束以harness 目录 `.workbuddy/specs/db_schema.sql`（业务库 `ecn_radar`）为准，
`backend/app/models.py` 已逐项对齐（G5）；`backend/init_db.py` 已禁用 `create_all`，
不会再建出缺列或默认值不一致的表。后端运行期只读写、不改动表结构。

| 表 / 项 | 已对齐的字段 / 约束 | 对齐要点 |
| - | - | - |
| `sys_user` | `id / username / password_hash / role / created_at / updated_at` | 补 `updated_at`；`password_hash` 长度对齐 `VARCHAR(255)` |
| `ecn` | `id / ecn_no / title / part_no / part_version / summary / safety_flag / status / created_by / created_at / updated_at` | 补 `updated_at`；`status` 用 `VARCHAR(16)`、`created_by` 可空对齐 DDL |
| `impact_item` | `id / ecn_id / object_type / object_ref / evidence_file / evidence_page / evidence_bom_row / source / status / updated_by / created_at / updated_at` + `UniqueConstraint("ecn_id","object_ref", name="uk_impact_ecn_ref")` | 补 `created_at` 与唯一约束；`source` 默认值对齐 DDL 为 `agent`；`object_ref` 用 `VARCHAR(255)` |
| `signoff` | `id / ecn_id / role / approver / opinion / status / signed_at / created_at / updated_at` | 补 `created_at / updated_at`；append-only 历史表，索引故意不唯一 |
| `change_log` | `id / ecn_id / action / from_version / to_version / operator / workshop_notified / published_at / created_at` | 补 `created_at`；`submit` 记「提交会签」事件作首次 pending 时间戳 |
| `doc_index` | `id / doc_type / file_name / page_no / part_no / doc_version / chunk_id / has_text_layer / created_at` | `file_name / part_no / doc_version` 改 `nullable=False`；`has_text_layer` 默认值改 `1`（第 12 问 A：1=有文本层）；补 `created_at` |
| 时间字段 | 全部 `created_at / updated_at` | Python 侧 `_now()` 填默认值，不依赖数据库默认值；DDL 另有默认值也不冲突 |
| `doc_index.page_no` / `evidence_page` / `evidence_bom_row` | 字符串存储 | 兼容「P12-13」「附件A」等写法 |
| 依据出处判定 | `evidence_file` 与 `evidence_page` 均须非空（见 `rules.has_evidence`） | **已按 D1 第 1 / 6 问 A 统一为文件名 + 页码均非空**，`evidence_bom_row` 仅作可选补充定位 |
| `impact_item (ecn_id, object_ref)` 唯一 | DDL 唯一约束 + 服务端「先查后插 + 捕获唯一键异常」双重保证 | 两层都在 |
| `pending → signed` 触发点 | 四方各自最新一条有效会签均为 `approved` 时推进 | 见第 8 节第 12 条（S1）；会签顺序为软校验 |
| 对象类型枚举 | `BOM_NODE` / `WORK_INSTRUCTION` / `PROCESS_CARD` / `GAUGE_LIST` | 字段名与 `.workbuddy/specs/db_schema.sql` 注释一致（G4）；前两类为 D1 第 5 问 B 必列 |

## 11. 冒烟脚本

服务启动后执行 HTTP 冒烟：

```bash
uv run python backend/tests_smoke.py
# 如服务不在默认地址：
ECN_BASE_URL=http://127.0.0.1:8000 uv run python backend/tests_smoke.py
```

规则级验证（不依赖 HTTP 服务，连库后用事务回滚，不写入持久数据）：

```bash
uv run python backend/tests_rules.py
```

`tests_smoke.py` 用 `httpx` 打真实服务，自包含（用随机用户名，不依赖 seed 数据），覆盖：
健康检查、注册（正常 / 重复 / 禁管理员 / 非法输入）、登录（正确 / 错误口令）、
当前用户、无效 token、ECN 与影响项 CRUD、分页结构、401、403、
唯一冲突、依据出处、必列类型、状态机非法跃迁、安全件未齐签登记台账被拒（1005）、
会签驳回回流、文档检索真实 MCP RAG 与依据回链预览；若已跑 `seed.py` 还额外验证管理员代签被拒。
另含缺陷回归：S1 单人 approve 仍 pending、四方齐签完整闭环（signed → logged → published）、
S2 append-only 留痕、S3 带留痕 draft 拒删、G1 非工艺员写操作 403、
G2 显式 null 不 500、T3 中文长口令不 500。
结尾打印 `PASS / FAIL` 统计，存在失败时退出码非 0。

`tests_rules.py` 用 SQLAlchemy 真实 session + 事务回滚，构造 `safety_flag=1` 且
`status=signed`、但无质量签的 ECN 断言 `assert_quality_sign_for_logged` 抛 1008，
并验证「真实质量部用户且 approved 不抛 / 伪造 approver 抛 1008」，同样打印
`PASS / FAIL` 并在失败时退出码非 0。

## 12. D5 边界与后续

- `GET /docs/search` 已接真实 RAG：经 MCP 协议调用独立 `mcp_server` 的 `doc_search`（Chroma），
  不再返回占位；工具失败 / 超时一律报 503，不降级、不伪造命中。
- `GET /docs/preview` 按 `file_name + page` 返回依据原文，只读校验 `doc_index` 登记；
  原文为本地复现用内联固定模拟文本（非真实 PDF），返回标注 `simulated: True`。
- 会签顺序为软校验，强约束由 D4 智能体强化。
- 不建库、不改动表结构；`init_db.py` 已禁用建表，6 张表由 harness 目录 `.workbuddy/specs/db_schema.sql` 建立。
- MCP server、Chroma / LangChain、前端页面不在本目录交付范围，后端只做协议客户端。

## 13. D5 真实 RAG 与依据预览（接口 + 复现）

### 检索链路

`GET /docs/search` → `app/mcp_bridge.py` → `MultiServerMCPClient`（复用
`agent/mcp_client.py` 的 `build_connection / unwrap / list_of`）→ 以 stdio 拉起
`.venv/Scripts/python.exe mcp_server/server.py`（cwd = 项目根）→ 取 `doc_search`
工具 → Chroma 检索 + `doc_index` 回链校验 → 返回命中。全程走 MCP 协议，
不直调普通函数、不伪造命中；模块级 `asyncio.Lock` 串行化避免并发各拉一个子进程，
`asyncio.wait_for(..., 25s)` 防挂起。

### 启动与复现（本地）

```bash
# 1) 幂等入库：固定模拟语料写入 doc_index + Chroma（已入库可跳过，重复运行安全）
uv run python mcp_server/ingest.py

# 2) 启动后端（示例用 8011 端口，避免与主会话默认端口冲突）
uv run uvicorn app.main:app --app-dir backend --port 8011

# 3) 冒烟（另一个终端）
ECN_BASE_URL=http://127.0.0.1:8011 uv run python backend/tests_smoke.py
```

### 接口返回

`GET /docs/search?q=作业指导书&part_no=B1-CAL-4821&top_k=3`（需 Bearer token）：

```json
{"code": 0, "msg": "ok", "data": {
  "query": "作业指导书", "part_no": "B1-CAL-4821", "top_k": 3,
  "items": [{"file_name": "WI-B1-CAL-4821-A.pdf", "page": "P12",
             "excerpt": "本地复现用模拟数据｜...", "score": 0.83,
             "part_no": "B1-CAL-4821", "doc_version": "A", "chunk_id": "chk_...",
             "preview_url": "/docs/preview?file_name=WI-B1-CAL-4821-A.pdf&page=P12"}],
  "returned": 3, "enabled": true, "source": "mcp:doc_search"}}
```

`q` 必填且不可为空串（空串报 1003）；`part_no` 默认 `""`；`top_k` 取 1..30，默认 5。
工具返回空命中时如实返回 `items: []` 且 `enabled: true`；MCP 调用失败 / 超时返回
`code=1500 / HTTP 503`，`msg` 带可见原因，不 fallback 成占位数据。

`GET /docs/preview?file_name=...&page=...`（需 Bearer token，未登录 401）：

```json
{"code": 0, "msg": "ok", "data": {
  "file_name": "WI-B1-CAL-4821-A.pdf", "page": "P12",
  "doc_type": "WORK_INSTRUCTION", "part_no": "B1-CAL-4821",
  "doc_version": "A", "text": "本地复现用模拟数据｜...",
  "chunk_id": "chk_...", "simulated": true,
  "note": "本地复现用内联固定模拟文本，非真实 PDF；原文不落盘",
  "source": "doc_index + corpus"}}
```

`file_name` / `page` 按 `mcp_server/corpus/docs_data.py` 的 `DOCUMENTS` 精确匹配，
找不到页码或 `(file_name, page_no)` 未在 `doc_index` 登记一律 404（不模糊匹配、不伪造）。
`docs_data.py` 的 `WI-B1-CAL-4821-A.pdf` 与 `seed.py` 影响项里的 `WI-B1-CAL-4821-A.pdf`
并不相同，用后者查预览会明确返回 404，属预期行为。

> 检索会拉起 MCP 子进程，单次请求耗时高于普通 CRUD；`tests_smoke.py` 对这几个请求
> 单独用 `httpx.Client(timeout=40)`，避免基线断言因超时误报。
