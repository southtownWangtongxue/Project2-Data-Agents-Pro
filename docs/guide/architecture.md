# 架构设计

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/app/harness/*`、`backend/app/api/v1/chat.py`、`backend/app/harness/tools/data_tools.py`、`backend/app/deepagent/harness.py`、`backend/configs/patch.json`。
> 本文描述**当前主路径**。`backend/app/graph/` 的 13 节点编排已归档（tag `legacy-graph-13node`），仅在 `HARNESS_MODE=off` 时作为回退路径存在，不应在此基础上新增功能。

## 1. 系统定位

DataAgent Pro 是面向业务人员的智能数据分析平台：用户用自然语言提问，系统在**一个主 Agent 循环**中自行决定调用哪些工具（查表结构、执行 SQL、检索知识库、生成图表），并把过程与结论流式返回前端。

核心安全原则：**读数据随意，改数据必批**。只读查询自动执行；写类 SQL 由 SQL 闸门判定为 `ask`，在 SSE 流内挂起，等待人工审批后恢复。

## 2. 分层架构

```text
┌──────────────────────────────────────────────────────────────┐
│ 表现层   React 18.3 + Ant Design X 2.9 + ECharts + zustand   │
├──────────────────────────────────────────────────────────────┤
│ 网关层   FastAPI：REST + SSE（/api/v1/chat/completions）      │
├──────────────────────────────────────────────────────────────┤
│ 智能体层 deepagents 0.7.32 主循环（create_deep_agent）        │
│          + Middleware（Todo / Filesystem / 压缩 / SQL 闸）     │
├──────────────────────────────────────────────────────────────┤
│ 能力层   Tools：schema / run_sql / knowledge / chart          │
│          Skills、MCP、插件子代理                                │
├──────────────────────────────────────────────────────────────┤
│ 基座层   LLM 路由 · RAG/Embedding · DB Connector · 事件溯源     │
├──────────────────────────────────────────────────────────────┤
│ 存储层   MySQL · PostgreSQL（可选）· Redis · Milvus            │
└──────────────────────────────────────────────────────────────┘
```

### 2.1 表现层

- 源码：`frontend-react/`（React 18.3 + Vite 5 + TypeScript）。
- UI：Ant Design 6 + Ant Design X 2.9（Bubble.List / Sender / Conversations / ThoughtChain / x-markdown）。
- 状态：zustand（`stores/chat.ts`、`auth.ts`、`config.ts`、`knowledge.ts`）；SSE 事件 → 消息的转换收敛在 `sdk/reducer.ts` 等纯函数中。
- 历史 Vue 3 版本冻结在 `frontend/`（tag `vue-legacy`），不参与构建与部署。

### 2.2 网关层

FastAPI 应用入口 `backend/app/main.py`，所有路由挂在 `/api/v1` 下。核心端点：

| 端点 | 作用 |
|---|---|
| `POST /chat/completions` | 对话主入口，SSE 流式返回 |
| `POST /approve` | 审批决策（approve / reject / edit） |
| `POST /chat/cancel` | 中断当前生成 |
| `GET/PATCH/DELETE /chat/sessions*` | 会话列表、详情、重命名、归档、删除 |
| `GET /chat/sessions/{id}/trajectory` | 事件轨迹 |
| `POST /chat/sessions/{id}/fork` | 从事件日志复制分支 |
| `POST /auth/login`、`GET /auth/me` | JWT 登录与当前用户 |
| `/config/*` | 模型、技能、插件、MCP、审批策略、能力目录 |
| `/knowledge/*` | 空间、成员、文档、发布、回滚、检索 |
| `/export/{csv,excel}`、`/files` | 导出与附件 |

完整清单以 `http://localhost:8001/docs` 为准；协议细节见 [对话接口](../api/chat-api.md)。

### 2.3 智能体层（主路径）

主路径由 `HARNESS_MODE=on` 启用（当前 `backend/configs/patch.json` 已设为 `on`）。`chat.py` 按模式分发：

| 模式 | 路径 | 说明 |
|---|---|---|
| `data` / `report` / `doc` | `harness/stream_harness.py` | 同一个 Agent，不同 SOP 片段与预算 |
| `task` | `chat.py::_stream_chat_deepagent` | 独立 DeepAgent 路径，保留兼容 |
| `HARNESS_MODE=off` | `graph/mode_router.py` | legacy 13 节点回退，不新增功能 |

主 Agent 由 `harness/agent_factory.py` 装配：

```text
create_deep_agent(
  model        = 当前 provider（配置中心热加载）
  system_prompt= 数据 SOP + 模式片段（data/report/doc）
  tools        = get_table_schema / run_sql / search_knowledge /
                 retrieve_knowledge / make_chart（统一过工具流水线）
  middleware   = TodoList + Filesystem（白名单，无 delete）
                 + EventedSummarization + ContextBudget + SqlGate
  subagents    = 插件 agents/*.md（可选）
)
```

Agent 是**进程内单例**，按装配指纹（提示词、工具、中间件、provider、温度、能力）缓存；任一装配输入变化会重建。请求级变量（用户、日期、模式、附件/引用）以 system 消息注入，不进入指纹。

### 2.4 能力层

| 能力 | 实现 |
|---|---|
| 表结构 | `get_table_schema(keywords)`：语义筛选相关表并返回 DDL |
| SQL 执行 | `run_sql(sql, purpose)`：只读优先 + 资源护栏 + 安全闸 |
| 知识检索 | `retrieve_knowledge` 返回结构化证据；`search_knowledge` 生成带引用回答 |
| 图表 | `make_chart`：输出 ECharts 配置 |
| Skills | `configs/skills.json` + 磁盘 `app/skills/skills` + catalog + 插件内 skills，三源合并 |
| MCP | `mcp_{server}_{tool}` 命名空间，按请求显式选择 |
| 子代理 | 插件 `agents/*.md` → deepagents SubAgent |

工具规格（docstring）就是模型看到的接口契约，改行为必须同步改 docstring。

### 2.5 基座层

- **LLM 路由**：`core/llm.py` + `core/config_manager.py`；provider 配置热加载，支持运行时切换上下文窗口与思考强度。`truststore.inject_into_ssl()` 在进程最早期注入系统证书库。
- **事件溯源**：`core/event_sourcing.py`，`session_events` append-only；`derive_messages()` 投影为前端消息，补 `turn_index`。
- **上下文预算**：`harness/context_budget.py` 负责估算与裁剪；`middleware/context_compression.py` 在 70% 裁剪工具结果、85% 触发内置摘要，并上报 `context_compressed`。
- **RAG**：`app/rag/*`，DashScope embedding（默认 1024 维），Milvus `kb_chunks`。
- **DB Connector**：`db/session.py`，当前支持 MySQL（asyncmy）与 PostgreSQL（asyncpg），由 `DB_TYPE` 切换。

### 2.6 存储层

| 存储 | 内容 |
|---|---|
| MySQL | 业务库、会话/节点/事件、知识库元数据、审批审计、用户与偏好 |
| PostgreSQL | 可选业务库（`DB_TYPE=postgresql`） |
| Redis | LangGraph checkpointer（TTL 1h）、限流/缓存 |
| Milvus | `kb_chunks`：`space_id / doc_id / status / version` 标量过滤 |

## 3. 一次请求的完整链路

```text
POST /chat/completions
  → JWT 鉴权 → 解析 mode / model / skills / attachments
  → 写入 user_message 事件
  → Agent 循环（模型决定是否调用工具）
      ├─ get_table_schema → run_sql → make_chart
      ├─ search_knowledge / retrieve_knowledge
      └─ 写 SQL → SqlGate → ask → interrupt → 审批 → resume
  → sse_bridge 把 Agent 事件翻译为 SSE
  → 落库最终态事件（sql/result/chart/analysis）
  → usage → done → title
```

时序、事件字段与 HITL 细节见 [运行时与流式协议](./runtime.md)。

## 4. 安全架构

四层防线：

1. **能力隔离**：模型只能通过工具触达数据库；工具外无隐式 DB 句柄。
2. **SQL 闸门**：`security.classify_sql` 分类 + `approval_policy` 档位 → `allow / ask / deny`（deny-by-default）。
3. **提示词规则**：SOP 明确只读优先、单条 SQL、禁止多语句。
4. **审计**：审批动作写 `approval_records`；知识库操作写 `kb_audit`。

> HITL waiter 目前是**进程内字典**（`core/hitl.py`）。单 worker 部署可用；多 worker / 多副本前必须改为 Redis pub/sub 或粘性会话，否则审批请求可能落到错误进程。详见 [安全机制](../advanced/security.md)。

## 5. 知识库与 ACL

```text
knowledge/<space_slug>/source/      人工维护的知识源
        │ OpenWiki（CI）
        ▼
knowledge/<space_slug>/openwiki/    Markdown + .claims + manifest
        │ publish-wiki（X-Publish-Token）
        ▼
kb_space / kb_document / kb_wiki_version
        ▼
kb_chunks（Milvus：space_id / doc_id / status / version）
        ▼
KnowledgePrincipal → 可访问空间过滤 → 带引用回答
```

- 空间：`personal`（本人）、`team`（成员）、`org`（全员只读）。
- 角色：`viewer < editor < publisher < owner`；平台管理员跨空间兜底。
- 检索先解析可访问 `space_id`，再查 Milvus，不做“先召回再过滤”。
- 发布成功才切换 `active_version`；失败保留旧版本；回滚只切指针。

详见 [空间与权限](../knowledge/permissions.md) 与 [OpenWiki GitOps](../knowledge/openwiki.md)。

## 6. 已归档的 legacy 架构

`backend/app/graph/` 保留了 13 节点 LangGraph 编排（clarify_plan → schema → sql_coder → security → execute → quality_gate → analyst → reporter/answer）。它的特征是**节点间路由由代码写死**，LLM 只在节点内执行。

Harness 主路径取代它的原因：让模型在步骤之间做决策（是否继续查、换什么写法、要不要检索知识库），而不是沿固定流水线走。legacy 仅用于回退对照，历史设计见 `docs/archive/reference/2026-06-26-legacy-workflow-13node.md`。

## 7. 技术选型说明

| 选择 | 理由 |
|---|---|
| FastAPI | 原生异步，SSE 直接由 `StreamingResponse` 承载 |
| deepagents / LangGraph | 有状态 Agent 循环、中间件、checkpointer、HITL interrupt/resume |
| SQLAlchemy async | 同一套代码适配 MySQL / PostgreSQL，连接池可控 |
| Redis checkpointer | 中断状态跨请求保存，TTL 1h |
| Milvus | 向量检索 + 标量过滤，支持空间/版本隔离 |
| React + Ant Design X | 官方对话组件与流式 Markdown，减少自研渲染层 |
