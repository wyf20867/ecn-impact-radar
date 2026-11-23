# ECN 影响雷达 · 前端（D5 实现，D6 视觉改版，D7 精修）

Vue3 + TypeScript + Element Plus + Vite。实现 5 个页面，对齐后端 `.workbuddy/specs/api_spec.md` / `.workbuddy/specs/db_schema.md` / `backend/app/schemas.py`、`constants.py`。

## 视觉设计

设计语言参考本机两个范例项目 `D:/zhihuiyunwei`（甘谷云路，主）与 `D:/zhikuangyun`（智矿云，次）：
浅色云控制台三段式布局——**左侧可折叠分组导航（232px）+ 顶栏面包屑/服务状态 + 内容区**；
分屏登录页（左深蓝 hero + 右白底表单卡）。设计令牌集中在 `src/theme.css`：
Ant 蓝 `#1677ff` 主操作色、钢蓝 `#2f6b9d` 品牌方块与导航 active 态、卡片圆角 10px + 柔阴影，
并覆盖 Element Plus `--el-color-primary`。

D7 精修口径（`src/theme.css` 内的约定）：

- **表格只保留横向分割线**，表头 12.5px 浅灰、行高 46px；操作列用文字按钮 + 细分隔，宽度按内容收窄。
- **标签统一「浅底同色字」**，无描边、圆角 6px，避免 Element 默认彩色描边抢占注意力。
- **页头统一「标题 + 一句说明 + 右侧动作」**，状态图例并入表格本身，不再在页头堆图例。
- **只读信息用键值列表（`.kv`）或短值网格（`.meta-grid`）**，长编号不会把标签挤成竖排。
- **空态统一为「细线图标 + 一句说明」**，不使用 Element 默认大插画。
- **窄屏（<1400px）隐藏次要列**（`src/composables/useCompact.ts`），避免固定操作列压住相邻列。
- **同页多视图用卡片内页签**（`/users`：用户管理 / 操作日志），不再向下堆叠第二张卡片；页签分隔线贯通整卡宽度。
- 界面**不设常驻提示条 / 横幅**，红线由后端规则 + 钩子约束，出错时才弹 toast。

## 技术栈与启动

- Node v22.22.2 / npm 10.9.7（已验证可用）
- 依赖：`vue`、`vue-router`、`element-plus`、`@element-plus/icons-vue`、`typescript`、`vite`、`@vitejs/plugin-vue`、`vue-tsc`、`@types/node`

```bash
cd frontend
npm install          # 允许联网安装依赖
npm run dev          # 启动开发服务器（默认 http://localhost:5173）
npm run build        # vue-tsc --noEmit && vite build，产物在 frontend/dist/
```

## 后端地址

- 后端 FastAPI：`http://127.0.0.1:8000`（`/health` 可探活）。
- 前端所有请求用相对路径 `/`（`src/api/http.ts`），`vite.config.ts` 的 dev proxy 把 `/auth`、`/ecn`、`/impact-items`、`/signoffs`、`/change-logs`、`/docs`、`/health` 转发到 8000，无需跨域配置。
- 所有业务接口带 `Authorization: Bearer <token>`；统一按 `{code, msg, data}` 处理：非 0 code 用 `ElMessage.error(msg)` 展示，401 清 token 并跳登录，列表接口返回 `data: {items, total, page, page_size}`。

> 运行前端前请先启动后端 FastAPI（`http://127.0.0.1:8000`）；前端只负责 `frontend/`，不修改后端。

## 演示账号（本地复现用模拟数据）

5 个演示账号由 `backend/seed.py` 灌入，统一口令 `demo123456`（seed.py 的 `DEMO_PASSWORD`）；登录页「一键填充」也填此值。

| 账号 | 角色 | 用途 |
| - | - | - |
| `engineer1` | 工艺员 ENGINEER | 录入 ECN、增删改影响项、提交会签、登记台账、人工发布 |
| `quality1` | 质量 QUALITY | 会签确认（安全件强制本人签） |
| `purchase1` | 采购 PURCHASE | 会签确认 |
| `workshop1` | 车间 WORKSHOP | 会签确认 |
| `admin1` | 管理员 ADMIN | 演示「管理员不得代签」 |

登录页提供 5 个账号「一键填充」按钮，便于 90 秒演示。

## 90 秒演示路径（页面顺序）

1. `/login`：点「工艺员 engineer1」一键填充 → 登录 → 自动跳 `/ecn`。
2. `/ecn`：新增一份 ECN（或直接选 `ECN-2026-0101`）→ 行内「进入核对」。若选用早期预置的演示单，其影响项依据可能是 D2 占位文件名，请先用「查看依据 → 检索 → 预览原文 → 回填依据」换成真实登记的出处。
3. `/impact`：查看依据回链（「查看依据」→ 检索 → 预览原文 → 回填依据）、可增删改影响项 → 点「提交会签」并二次确认（清单锁定、进入四方会签）。
4. `/signoff`：**工艺员本人也要签**——保持 `engineer1` 登录先在会签页点「确认」，再依次切换 `quality1` / `purchase1` / `workshop1` 登录确认（工艺→质量→采购→车间；四方齐签后主单才进入 signed）；用 `admin1` 可看到「管理员不得代签」禁用。录制时建议把 4 个账号预先分别登录在不同标签页/浏览器配置文件，避免 90 秒内反复退出登录。
5. `/changelog`：用 `engineer1` 登录 → 选该 ECN → 「登记台账」（勾选「通知车间换版」）→ 「人工发布」并二次确认 → 展示 published 状态与发布时刻。

> 每一步都保留人工确认点：提交会签、人工发布必须弹 `ElMessageBox.confirm` 二次确认；系统不会定时或后台发布。

## 5 个页面各自的业务动作

| 页面 / 路由 | 业务动作 |
| - | - |
| 登录注册 `/login` | 登录、演示账号一键填充、写 localStorage（注册入口不在界面开放） |
| ECN 录入 `/ecn` | 按 part_no / status 筛选 + 分页、新增 / 编辑 / 删除弹窗、安全件开关、进入核对跳转；仅工艺员可写 |
| 影响项核对 `/impact` | 选 ECN、增删改影响项（文件+页码必填校验）、依据回链抽屉（检索/预览/回填）、提交会签二次确认 |
| 会签 `/signoff` | 待签 ECN 列表、四方最新有效会签一览、确认 / 驳回（带意见）、append-only 历史留痕时间线 |
| 变更台账 `/changelog` | 台账列表、`A → B` 换版时间线、登记台账弹窗（通知车间换版）、人工发布二次确认、发布时刻展示 |

## 红线（后端规则 + 代码约束，界面不设常驻说明）

- 不得自动发布到车间：发布必须由人点击触发，系统不会定时或后台发布。
- PLM BOM 只读：导出数据只读引用，不得改写 PLM 里的 BOM。
- 安全件须质量部本人签：系统不得代签，缺质量部本人签不得登记台账。
- 只在工厂内网：不对外发送数据，本地是复现环境。

## 已知限制

- 文档检索走 MCP `doc_search`（真实 RAG）；语料为 `mcp_server` 内联的「本地复现用模拟数据」（`simulated: true`），无真实 PDF、无文本层 / OCR，界面已如实标注。
- 依据须在 `doc_index` 登记（文件名 + 页码，如 `WI-B1-CAL-4821-A.pdf` / `P12`）；`/docs/preview` 找不到会 404。检索首次零命中时前端自动放宽到零件号兜底检索一次并标注，仍无命中则如实展示空态，不伪造命中。
- 前端不做大屏 / 流程引擎 / 权限中心，页面恰好 5 个（抽屉、对话框不算页面）。
- 未接真实 PLM、车间系统；「发布」只改本地 ECN 主单状态并写台账发布时刻，不推送外部系统。
- 登录态存 localStorage，token 失效由请求层统一清 token 并跳登录，不做静默刷新。
