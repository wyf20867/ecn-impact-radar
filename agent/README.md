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
- 实测数字见 `06-D3-验收记录.md`；server 侧说明见 `mcp_server/README.md`。
