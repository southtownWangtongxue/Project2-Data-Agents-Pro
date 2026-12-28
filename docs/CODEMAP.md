# DataAgent Pro CodeMap

> **生成日期**：2026-11-26
> **核对范围**：仓库目录、`README.md`、`AGENTS.md`、`CLAUDE.md`、`docs/guide/architecture.md`、`docs/guide/runtime.md`、`docs/HANDOVER.md`、`docs/develop/frontend-dev.md`，以及后端 `app/`、前端 `frontend-react/src/` 的主要实现文件。
> **代码规模**：后端 Python 约 **19,265 行**；前端 TS/TSX 约 **11,671 行**（按当前工作区文件统计）。
> **说明**：本轮是只读梳理，未启动后端/前端，也未执行测试。文中“72 passed / 27 passed”来自仓库文档与既有测试记录，不代表本轮重新验证的结果。

---

## 0. 30 秒读懂

DataAgent Pro 是“自然语言 → SQL → 执行 → 表格/图表 → 分析结论”的业务数据分析平台。

- **一个主 Agent**：`deepagents.create_deep_agent` 装配工具与中间件，模型自己决定查表结构、跑 SQL、检索知识库、画图。
- **一条 SSE 主链路**：`POST /api/v1/chat/completions` 返回 20 类事件，前端 `sdk/reducer.ts` 把事件折叠成消息卡。
- **两条安全线**：只读 SQL 直接执行；写类 SQL 经 `SqlGateMiddleware` 判定为 `ask` 后在流内挂起，等人工审批再 `Command(resume)`。
- **三层持久化**：MySQL（会话/节点/事件/知识库元数据）、Redis（LangGraph checkpointer，TTL 1h）、Milvus（知识库 chunk）。
- **一个历史兼容层**：`graph/` 的 13 节点编排已归档，只在 `HARNESS_MODE=off` 时回退。

---

## 1. 运行时拓扑

```text
┌──────────────────────────────────────────────────────────────────┐
│ 浏览器 / 桌面壳                                                     │
│ React 18.3 + Ant Design 6 + Ant Design X 2.9 + ECharts + zustand  │
│ 路由：/login  /chat  /admin/{overview,llm,skills,plugins,knowledge,mcp,approval}
└───────────────┬──────────────────────────────────────────────────┘
                │ HTTP + SSE（JWT Bearer）
                ▼
┌──────────────────────────────────────────────────────────────────┐
│ FastAPI  app/main.py  →  /api/v1/*                                │
│ auth · chat · approve · config · skills · plugins · preferences    │
│ knowledge · datasource · export · files · schedule · stop         │
└───────────────┬──────────────────────────────────────────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────────────┐
│ 对话分发（api/v1/chat.py）                                          │
│ AgentLoopRunner.build_request → 压缩/变量/上下文                    │
│ HARNESS_MODE=on 且 mode∈{data,report,doc} → harness/stream_harness │
│ mode=task → _stream_chat_deepagent（独立 DeepAgent 路径）           │
│ HARNESS_MODE=off → graph/mode_router（legacy 13 节点）              │
└───────────────┬──────────────────────────────────────────────────┘
                │
                ▼
┌──────────────────────────────────────────────────────────────────┐
│ deepagents 主循环                                                   │
│ 工具：get_table_schema / run_sql / search_knowledge /              │
│       retrieve_knowledge / make_chart / web_search / Skill / MCP   │
│ 中间件：TodoList · Filesystem 白名单 · EventedSummarization ·       │
│         ContextBudget · SqlGate                                     │
│ 单例：按装配 spec 指纹缓存，模型/提示词/工具/能力变化自动重建          │
└───────┬───────────────────────┬───────────────────────┬──────────┘
        │                       │                       │
        ▼                       ▼                       ▼
   业务数据库               Milvus kb_chunks          Redis checkpointer
   (MySQL/PG/…)            (知识库检索)              (HITL 中断状态)
        │
        ▼
   MySQL：chat_sessions / chat_nodes / session_events / approval_records
          kb_space / kb_space_member / kb_document / kb_wiki_version / kb_audit
          user_capability_prefs / da_sys_user
```

开发端口：前端 `5173`，后端默认 `8001`（README/AGENTS 约定；`app/core/config.py` 的 `APP_PORT` 默认仍是 8000）。容器内 nginx `80` → uvicorn `8000`。

---

## 2. 代码地图

### 2.1 后端入口与路由

| 位置 | 职责 | 关键点 |
|---|---|---|
| `backend/app/main.py` | FastAPI 应用入口 | 最先执行 `truststore.inject_into_ssl()`；lifespan 建表、启动配置 watcher、应用 `patch.json`、初始化 checkpointer、异步预热 LLM/DB；CORS 只允许 `localhost:5173`；挂载 `/api/v1`；`/health` |
| `backend/app/api/v1/__init__.py` | 路由汇总 | 13 个子路由：auth / chat / approve / datasource / export / files / stop / config / skills / plugins / preferences / knowledge / schedule |
| `backend/app/api/deps.py` | 依赖注入 | JWT 当前用户、管理员判定等 |
| `backend/app/api/v1/auth.py` | 登录与当前用户 | `POST /auth/login`、`GET /auth/me`；`user_type == "00"` 为管理员 |
| `backend/app/api/v1/chat.py` | 对话与会话 | 2,382 行；`POST /chat/completions` 是主入口；会话列表/详情/重命名/归档/删除/目标/fork/trajectory/derived-messages/export；legacy 与 deepagent 两个生成器也在这里 |
| `backend/app/api/v1/approve.py` | 审批 | `POST /approve`；审批档位与审计记录 |
| `backend/app/api/v1/config_api.py` | 配置中心 | 模型、能力目录、技能、MCP、生效开关、patch 重载、setup-status |
| `backend/app/api/v1/skills.py` / `plugins.py` / `preferences.py` | 能力治理 | 都挂在 `/config` 下；技能导入/社区源、插件安装/启停、个人启用偏好 |
| `backend/app/api/v1/knowledge_api.py` | 知识库 | 空间、成员、文档、Wiki 发布/回滚、版本、审计、检索 |
| `backend/app/api/v1/datasource.py` / `export.py` / `files.py` / `schedule.py` | 辅助能力 | 数据源列表、CSV/Excel 导出、附件上传、定时任务 |

### 2.2 对话主链路（Harness，当前主路径）

| 文件 | 职责 | 说明 |
|---|---|---|
| `backend/app/harness/stream_harness.py` | SSE 生成器 | 设置 provider/thinking/能力/模式/知识库身份；装配 Agent；`agent.astream(..., stream_mode=["updates","messages"])`；15s 心跳用 `asyncio.shield` 保护 `__anext__`；瞬时错误整段重放；墙钟熔断；HITL 等待与 `Command(resume)`；`usage → done → title` 收尾；事件溯源双写 |
| `backend/app/harness/agent_factory.py` | Agent 装配 | `SYSTEM_PROMPT` + `report_sop` / `doc_sop`；工具 + 中间件；`_agent_spec()` 是“行为影响参数”的单一来源；`_spec_fingerprint()` 缓存单例；能力（Skill/MCP/子代理）进指纹 |
| `backend/app/harness/sse_bridge.py` | Agent 事件 → SSE | `messages` 模式只发 `token`/`reasoning`；`updates` 模式发 `plan`/`tool_call`/`sql`/`result`/`chart`/`tool_result`/`approval_required`；`tool_call` 只从完整 `tool_calls` 发，避免参数残缺 |
| `backend/app/harness/sql_gate.py` | SQL 闸门纯函数 | `allow / ask / deny`；非法分类按 `deny`；审批档位 `read_only / workspace_write / full_access` |
| `backend/app/harness/sql_gate_middleware.py` | SQL 闸门中间件 | 在工具执行前拦截 `run_sql`；`ask` 触发 LangGraph interrupt |
| `backend/app/harness/context_budget.py` | 上下文预算 | token 估算、70% 裁剪工具结果、预算上报通道 |
| `backend/app/harness/middleware/context_compression.py` | 事件化压缩 | 70% `trim_tools`；85% `EventedSummarizationMiddleware` 摘要；`/compact` 手动压缩；上报 `context_compressed` |
| `backend/app/harness/tools/data_tools.py` | 数据工具 | `get_table_schema` / `run_sql` / `search_knowledge` / `retrieve_knowledge` / `make_chart`；护栏：200 行、200,000 字符、1MB、60s；失败以 JSON 返回，不抛业务异常 |
| `backend/app/harness/tools/__init__.py` | 工具注册 | `get_data_tools()` |
| `backend/app/harness/shadow.py` / `shadow_stream.py` | 影子模式 | `HARNESS_MODE=shadow` 时 legacy 收尾后后台双跑比对，不影响主流程 |

### 2.3 基座层

| 文件 | 职责 | 关键点 |
|---|---|---|
| `backend/app/core/llm.py` | LLM 路由 | provider 选择、key/base 解析、`enable_thinking`/`reasoning_effort` 走 `extra_body`、`reasoning_content` 补丁；**补丁在模块加载期执行，改后要整进程重启** |
| `backend/app/core/config.py` | 环境配置 | `Settings` 从项目根 `.env` 读取；`HARNESS_MODE` 默认 `off`，`EVENT_SOURCING_ENABLED=True`，`TURN_EVENT_ENABLED=True`，`AGENT_LOOP_ENABLED=True`，`PROMPT_SECTION_ENABLED=False`，`SEAM_ENABLED=False`，`EXEC_TOOLS_ENABLED=False` |
| `backend/app/core/config_manager.py` | provider 配置热加载 | `configs/llm_providers.json` + watchdog |
| `backend/app/core/config_layer.py` | 运维补丁层 | `configs/patch.json` 覆盖白名单开关；当前 `{"HARNESS_MODE": "on"}` |
| `backend/app/core/config_bootstrap.py` | 首次配置状态 | `setup-status` 的判定 |
| `backend/app/core/agent_loop.py` | R20 统一循环驱动器 | `AgentLoopRunner.build_request` 负责压缩、运行时变量、上下文；`chat.py` 用它决定 profile |
| `backend/app/core/compaction.py` | 确定性历史压缩 | 保留最近 K 条，旧消息替换为摘要 |
| `backend/app/core/event_sourcing.py` | 事件溯源 | `session_events` append-only；`EventType`；`derive_messages()` 投影；`derive_llm_messages()`；`fork()`；`turn_start/turn_end`；不变量检查 |
| `backend/app/core/usage_metrics.py` | Token/上下文计量 | `UsageMeter`、`build_usage_event`、`context_breakdown`（system_prompt / tool_defs / messages） |
| `backend/app/core/hitl.py` | 人工审批等待 | **进程内字典** waiter；单 worker 可用，多 worker 需 Redis pub/sub 或粘性会话 |
| `backend/app/core/stream_protocol.py` / `stream.py` | 流协议 | SSE 事件类型常量；流上下文/队列 |
| `backend/app/core/security.py` | SQL 分类 | 正则 + LLM 二次确认；LLM 只能升级风险，不能降级 |
| `backend/app/core/approval_policy.py` | 审批档位 | `read_only` / `workspace_write` / `full_access` |
| `backend/app/core/tool_pipeline.py` | R9 工具流水线 | 参数审计、超时、耗时、结果截断、异常兜底 |
| `backend/app/core/capabilities.py` | 能力目录 | 技能、MCP、子代理的统一索引；与个人偏好交集 |
| `backend/app/core/skills_registry.py` / `skill_sources.py` / `plugins.py` / `preferences.py` | 能力治理 | 技能三源合并、社区源、插件、个人启用集 |
| `backend/app/core/request_context.py` / `reasoning.py` / `llm_retry.py` | 请求上下文/推理/重试 | 请求级 ContextVar、reasoning 解析、瞬时错误判定 |
| `backend/app/core/files_store.py` / `memory_layer.py` / `prompt_section.py` / `seam.py` | 预留/扩展 | 文件存储、记忆层、PromptSection、能力接缝（部分 flag 休眠） |

### 2.4 知识库与 RAG

| 文件 | 职责 |
|---|---|
| `backend/app/knowledge/access.py` | 空间 ACL、角色判定（viewer < editor < publisher < owner） |
| `backend/app/knowledge/principal.py` | `KnowledgePrincipal`：请求级用户身份，检索必须先过滤可访问空间 |
| `backend/app/knowledge/publish.py` | Wiki 发布/版本切换 |
| `backend/app/knowledge/citations.py` | 引用格式化 |
| `backend/app/rag/embeddings.py` | DashScope embedding（默认 1024 维、批量 10 条） |
| `backend/app/rag/retriever.py` | Milvus `kb_chunks` 检索（space_id/doc_id/status/version 标量过滤） |
| `backend/app/rag/wiki_ingest.py` | OpenWiki 产物入库 |
| `backend/app/rag/knowledge.py` | 知识库门面 |
| `backend/app/models/knowledge.py` | `kb_space` / `kb_space_member` / `kb_document` / `kb_wiki_version` / `kb_audit` |

### 2.5 数据层与模型

| 文件 | 职责 |
|---|---|
| `backend/app/db/session.py` | async engine/session；`DB_TYPE=mysql` 或 `postgresql` |
| `backend/app/db/dialects/{mysql,postgresql,oracle,sqlserver}.py` | 方言差异 |
| `backend/app/models/session.py` | `chat_sessions` / `chat_nodes` / `session_events` |
| `backend/app/models/user.py` | `da_sys_user` |
| `backend/app/models/approval.py` | `approval_records` |
| `backend/app/models/preference.py` | `user_capability_prefs` |
| `backend/app/models/seed.py` | 默认管理员等种子数据 |

### 2.6 Legacy 与独立路径（只读，不要新增功能）

| 目录 | 说明 |
|---|---|
| `backend/app/graph/` | 13 节点 LangGraph：clarify_plan → schema → sql_coder → security → execute → quality_gate → analyst → reporter/answer；`HARNESS_MODE=off` 才走 |
| `backend/app/agents/` | legacy 专家节点与 RAG/SQL/图表辅助（`schema_agent`、`sql_coder`、`security`、`analyst`、`reporter`、`rag_agent`、`title_generator` 等） |
| `backend/app/deepagent/` | `mode=task` 的独立 DeepAgent 路径；`harness.py` 的 `create_deep_agent` 也被 Harness 复用 |

### 2.7 前端地图

```text
frontend-react/src/
├── main.tsx                 ConfigProvider(dark) → AntdApp → XProvider → BrowserRouter
├── App.tsx                  路由表
├── pages/
│   ├── Chat.tsx             对话工作台：侧栏 + 消息区 + 输入区 + 读数条
│   ├── Login.tsx            登录
│   ├── AdminLayout.tsx      配置中心框架
│   └── admin/               Overview / Llm / Skill / Plugin / Knowledge / Mcp / Approval
├── components/
│   ├── chat/                见下表
│   ├── knowledge/           SpaceDetail / KnowledgeSearchPanel
│   ├── admin/               CardList / ModelFormDialog / SkillImportDialog / SkillSourcesPanel
│   ├── bits/                Icon / Markdown / Aurora / ClickSpark / TypeText / reactbits
│   └── vendor/reactbits/    AnimatedList / GlareHover
├── sdk/
│   ├── protocol.ts          SSE 常量 + SSEEvent + Msg/Step 类型
│   ├── DataAgentProvider.ts fetch + XStream 消费 SSE
│   ├── reducer.ts           纯函数：事件 → ChatState
│   ├── blocks.ts            纯函数：消息 → 过程块/独立块
│   ├── history.ts           历史投影 → Msg（合并 reasoning、turn_index、tool_chain）
│   ├── approval.ts          审批状态机
│   └── *.test.ts            vitest
├── stores/
│   ├── chat.ts              会话/消息/流编排/排队/取消/用量（741 行）
│   ├── auth.ts / config.ts / admin.ts / knowledge.ts / theme.ts
├── api/client.ts            fetch + JWT + 统一错误 + 上传/下载
├── theme/tokens.ts          antd 暗色令牌
└── index.css                CSS 变量 + Tailwind + 动画
```

**对话组件职责**

| 组件 | 职责 |
|---|---|
| `MessageList.tsx` | 消息列表、自动滚动、按轮次过滤、锚点 |
| `MessageItem.tsx` | 按 `Msg.kind` 分发渲染器 |
| `ProcessPanel.tsx` | 过程类消息（思考/工具/SQL/结果）统一折叠容器 |
| `DeepThink.tsx` | 深度思考卡：生成中展开、完成后折叠、多轮列表 |
| `SQLCard.tsx` / `ResultTable.tsx` / `ChartView.tsx` | SQL、结果表、ECharts |
| `ApprovalCard.tsx` | 审批三态：approve / reject / edit |
| `PlanCard.tsx` / `ClarifyCard.tsx` / `ErrorCard.tsx` | 计划、追问、错误 |
| `SenderInput.tsx` | 输入区：模式、模型、深度思考、附件、@ / 命令 |
| `ModelSelector.tsx` | 模型选择 + 上下文窗口 / 思考强度 |
| `StatBar.tsx` / `StatPopovers.tsx` | 底部读数条与三弹窗（会话统计 / Token / 上下文） |
| `TurnNavigator.tsx` | “第 N/M 轮”切换与右侧光条 |
| `SessionPickerModal.tsx` | 批量选择/删除会话 |
| `SubagentNode.tsx` | 子代理轨迹 |
| `ChatSidebar.tsx` / `WelcomePanel.tsx` | 会话侧栏、空态欢迎 |
| `CapabilityPanel.tsx` / `InputContextBar.tsx` / `ModeSwitcher.tsx` | 能力选择、输入上下文、模式切换 |

### 2.8 文档地图

| 文档 | 内容 |
|---|---|
| `docs/guide/architecture.md` | 分层架构、技术选型、legacy 说明 |
| `docs/guide/runtime.md` | 一次请求的运行时、SSE 20 类事件、流式稳定性约定 |
| `docs/HANDOVER.md` | 当前真实状态、已知缺口、开发约定 |
| `docs/api/chat-api.md` | 对话/审批接口字段 |
| `docs/advanced/security.md` | SQL 分类、审批档位、HITL |
| `docs/advanced/database-access.md` | 数据库接入 |
| `docs/advanced/rag-config.md` | RAG/Embedding 配置 |
| `docs/develop/agent-dev.md` | 改 Agent / 加工具 |
| `docs/develop/frontend-dev.md` | 前端目录、SSE 数据流、视觉约定 |
| `docs/knowledge/openwiki.md` / `permissions.md` | Wiki GitOps、空间权限 |
| `docs/archive/` | 历史计划、测试报告、差距分析、DSH 源码笔记 |

---

## 3. 一次对话的端到端链路

```text
1. 登录
   POST /api/v1/auth/login → JWT → localStorage('token')
   GET  /api/v1/auth/me   → 用户信息

2. 打开工作台
   GET /api/v1/chat/sessions?limit=30&offset=0
   GET /api/v1/chat/suggestions
   GET /api/v1/config/llm（模型列表/上下文窗口/思考能力）

3. 发送消息
   SenderInput → stores/chat.sendMessage()
   → 组装 history（SQL/结果转摘要）
   → streamChat(body) → POST /api/v1/chat/completions

4. 后端入口
   chat.py：JWT → 取最后一条 user message
   → AgentLoopRunner.build_request（压缩/运行时变量/上下文）
   → check_history_invariant（R16，不阻断）
   → 按 HARNESS_MODE + mode 分发

5. Harness 运行
   set_provider(model) / set_thinking_mode / set_capabilities
   → set_current_mode / set_knowledge_user / set_manual_compaction
   → build_harness_agent()（spec 指纹命中则复用单例）
   → agent.astream(input, config, stream_mode=["updates","messages"])

6. 事件桥接
   HarnessEventBridge.feed(event)
   messages → token / reasoning
   updates  → plan / tool_call / sql / result / chart / tool_result
   __interrupt__ → approval_required → hitl.wait_for → Command(resume)

7. 落库
   富事件 → _es_flush → session_events（reasoning 连续片段先合并）
   user_message / turn_start / turn_end / analysis 也写入

8. 收尾
   usage（token + context 三段） → done → 异步 title

9. 前端消费
   DataAgentProvider（XStream）→ onEvent
   → usage/context_compressed/title 由 store 消费
   → 其余 applyEvent(reducer) → messages
   → blocks.buildBlocks() → MessageList / ProcessPanel / 各类卡片
```

**审批路径**：

```text
tool_call(run_sql)
  → SqlGateMiddleware 分类
  → ask
  → LangGraph interrupt
  → SSE approval_required（thread_id / sql / reason）
  → ApprovalCard
  → POST /api/v1/approve {task_id, action, comment, edited_sql?}
  → hitl.resolve
  → Command(resume=decision)
  → 继续 astream
```

---

## 4. 关键契约

### 4.1 SSE 事件（20 类，只增不改）

| 事件 | 后端产出 | 前端消费 | 用途 |
|---|---|---|---|
| `thread_id` | `stream_harness.py` | `chat.threadId` | 会话标识 |
| `status` | 多处 | 状态胶囊/审批回戳 | 阶段状态、重试、审批结果 |
| `reasoning` | `sse_bridge._on_messages` | `DeepThink` / `ProcessPanel` | 模型思考增量 |
| `thinking` | legacy 节点 | `ProcessPanel` | 过程提示 |
| `token` | `sse_bridge._on_messages` | 正文 Bubble | 正文增量 |
| `tool_call` | `sse_bridge._on_updates` | `ToolCard` / `ProcessPanel` | 工具调用（完整参数） |
| `tool_result` | `sse_bridge._on_tool_messages` | `ToolCard` / `ProcessPanel` | 工具结果摘要 |
| `sql` | `sse_bridge._rich_events` | `SQLCard` | 执行的 SQL |
| `result` | `sse_bridge._rich_events` | `ResultTable` | 查询结果 |
| `chart` | `sse_bridge._rich_events` | `ChartView` | ECharts 配置 |
| `plan` | `sse_bridge._on_todos` | `PlanCard` / `ProcessPanel` | Todo 清单 |
| `clarification` | legacy | `ClarifyCard` | 追问 |
| `approval_required` | `_on_interrupt` | `ApprovalCard` | 写 SQL 审批 |
| `quality_feedback` | legacy | 已保留 | 质量门反馈 |
| `node_started` | legacy | 已保留 | 节点开始 |
| `usage` | `build_usage_event` | `StatBar` / `StatPopovers` | token + 上下文三段 |
| `context_compressed` | 压缩中间件 | store 轻提示 | 裁剪/摘要 |
| `title` | 流末异步 | 侧栏标题 | 会话标题 |
| `error` | 异常路径 | `ErrorCard` | 错误 |
| `done` | 流末 | 解锁生成态 | 结束 |

**字段口径（踩过坑）**

- `sql` 事件：前端取 `ev.sql || ev.content`；落库取 `payload.content or payload.sql`。
- `reasoning`：流式增量，落库前必须合并连续片段；前端历史映射也会合并。
- `usage`：扁平结构；`context.window` 优先级 `provider.context_window > settings.CONTEXT_WINDOW > 1,000,000`。
- `context_compressed`：`stage=trim_tools|summarize`；非消息事件，store 消费。
- `plan.todos`：`{id,title,status}`；没有该字段时前端走 legacy `steps` 语义。

### 4.2 请求体（`POST /chat/completions`）

```json
{
  "messages": [{"role": "user", "content": "统计各表数据量"}],
  "stream": true,
  "mode": "data",
  "model": "qwen-flash",
  "web_search": true,
  "thinking": false,
  "thread_id": "admin:uuid",
  "skills": ["..."],
  "mcp_servers": ["..."],
  "agents": ["..."],
  "command": "compact",
  "attachments": ["file_id"],
  "references": [{"type": "table", "id": "...", "label": "..."}],
  "slots": {"key": "value"}
}
```

`mode`：`data` / `report` / `doc` 走 Harness；`task` 走独立 DeepAgent；前端 UI 目前只暴露“分析 / 报告”。

### 4.3 REST 路由域

| 前缀 | 代表端点 |
|---|---|
| `/api/v1/auth` | `POST /login`、`GET /me` |
| `/api/v1/chat` | `POST /completions`、`POST /cancel`、`POST /stop`、`GET /suggestions`、`GET/PATCH/DELETE /sessions*`、`GET /sessions/{id}/trajectory`、`POST /sessions/{id}/fork`、`GET/PUT /sessions/{id}/goal` |
| `/api/v1/approve` | `POST /`、`GET/PUT /policy`、`GET /records` |
| `/api/v1/config` | `GET /llm`、`POST /llm/test`、`PATCH /llm/{id}/runtime`、`GET /capabilities`、`GET /skills`、`GET /mcp`、`GET /effective`、`POST /patch/reload` |
| `/api/v1/knowledge` | `GET/POST /spaces`、成员/文档、`POST /publish-wiki`、`POST /rollback`、`GET /versions`、`POST /search` |
| `/api/v1/export` | `POST /csv`、`POST /excel` |
| `/api/v1/files` | `POST /`、`POST /longtext`、`GET/DELETE /{file_id}` |
| `/api/v1/datasource` | `GET /list` |
| `/api/v1/schedule` | `GET /list`、`POST /create`、`PUT /{id}/toggle`、`DELETE /{id}` |

### 4.4 鉴权与权限

- JWT Bearer；`JWT_SECRET` 默认值仅用于开发，生产必须覆盖。
- `user_type == "00"` = 管理员：安装/导入/删除/全局启停/社区源管理。
- 普通用户只能改自己的启用集：`user_capability_prefs`，`GET/PUT /config/preferences`。
- 能力生效链路：全局启用 ∩ 个人启用 ∩ 本轮显式选择（`skills` / `agents` / `mcp_servers`）。
- 知识库：`personal` 仅本人；`team` 按成员角色；`org` 全员只读；管理员跨空间兜底。

### 4.5 存储

| 存储 | 内容 |
|---|---|
| MySQL / PostgreSQL | `chat_sessions`、`chat_nodes`、`session_events`、`approval_records`、`kb_*`、`user_capability_prefs`、`da_sys_user` |
| Redis | LangGraph checkpointer（TTL 1h）、缓存/限流 |
| Milvus | `kb_chunks`：`space_id / doc_id / status / version` 标量过滤 |
| 本地文件 | `backend/uploads/`（附件）、`knowledge/<space_slug>/source|openwiki` |

---

## 5. SSE → 状态 → UI 映射

```text
DataAgentProvider.streamChat()
  └─ onEvent(ev)
       ├─ title              → sessions 标题
       ├─ context_compressed → compression + 5s 轻提示
       ├─ usage              → usage / sessionStats / contextUsage
       ├─ token              → 首 token 计时 + reducer 正文
       ├─ tool_call/result   → 工具耗时累计 + reducer 工具卡
       ├─ thread_id          → chat.threadId
       └─ 其余               → reducer.applyEvent()
                                 └─ messages: Msg[]
                                      └─ blocks.buildBlocks()
                                           ├─ process（reasoning/thinking/tool/sql/result）
                                           └─ 独立块（text/chart/plan/clarification/approval/error）
                                                └─ MessageItem 分发渲染
```

**状态字段速查**

| 字段 | 来源 | 用途 |
|---|---|---|
| `chat.messages` | reducer | 消息列表 |
| `chat.threadId` | `thread_id` 事件 | 续聊/取消/审批 |
| `isGenerating` | sendMessage/done/error | 生成中判断（不要用 `isLoading`） |
| `isLoading` | 历史加载/流开始 | 历史加载态 |
| `usage` | `usage` 事件/历史接口 | Token 三弹窗 |
| `contextUsage` | `usage.context` / 前端估算 | 上下文占比 |
| `sessionStats` | 每轮累加 | 会话统计弹窗 |
| `turns` / `currentTurnIndex` | 历史 `nodes` / `turn_index` | 多轮切换 |
| `pendingQueue` | 生成中再次发送 | 排队发送 |
| `approval`（Msg 内） | `approval_required` / `status` | 审批卡状态 |

---

## 6. 配置与运行时开关

| 配置 | 位置 | 当前值/默认 | 作用 |
|---|---|---|---|
| `HARNESS_MODE` | `.env` / `configs/patch.json` | `patch.json` 覆盖为 `on` | `on` Harness；`shadow` 双跑；`off` legacy |
| `HARNESS_RECURSION_LIMIT` | `Settings` | `40` | 图递归上限；report 翻倍 |
| `HARNESS_MAX_SECONDS` | `Settings` | `300` | 墙钟熔断；report 翻倍 |
| `EVENT_SOURCING_ENABLED` | `Settings` | `True` | 事件溯源双写/投影 |
| `TURN_EVENT_ENABLED` | `Settings` | `True` | turn_start/turn_end 与不变量检查 |
| `AGENT_LOOP_ENABLED` | `Settings` | `True` | R20 统一循环驱动器 |
| `PROMPT_SECTION_ENABLED` | `Settings` | `False` | PromptSection 分层（休眠） |
| `SEAM_ENABLED` | `Settings` | `False` | 能力接缝（休眠） |
| `EXEC_TOOLS_ENABLED` | `Settings` | `False` | 受控 write_file/run_command（默认关闭） |
| `CONTEXT_WINDOW` | `Settings` / provider | provider `context_window` 优先 | 上下文分母 |
| `TOOL_PIPELINE_ENABLED` | `Settings` | `True` | R9 工具流水线 |
| `CONTEXT_COMPACTION_ENABLED` | `Settings` | `True` | 确定性历史压缩 |
| `DB_TYPE` | `.env` | `mysql` | `mysql` / `postgresql` |
| `KNOWLEDGE_COLLECTION_NAME` | `.env` | `kb_chunks` | Milvus collection |
| `KNOWLEDGE_PUBLISH_TOKEN` | `.env` | 空 | CI 发布 token；为空时只允许管理员 JWT |

配置文件（`backend/configs/`）：`llm_providers.json`、`llm_vendors.json`、`mcp_servers.json`、`skills.json`、`plugins.json`、`approval_policy.json`、`patch.json`、`skill_sources.json`、`input_templates.json`、`command_whitelist.json`。`config_manager` 用 watchdog 热加载；`patch.json` 只覆盖白名单开关。

当前 `llm_providers.json` 中启用的 provider 是 `qwen-flash`（`qwen3.8-flash`，窗口 1,000,000）；`agnes`、`nemotron-3-ultra` 为禁用状态。

---

## 7. 测试地图与验证门禁

| 层 | 文件 | 覆盖 |
|---|---|---|
| 后端 | `tests/test_usage_metrics.py` | usage 计量/上下文三段 |
| 后端 | `tests/test_event_projection.py` | 事件投影/历史恢复 |
| 后端 | `tests/test_sql_guardrails.py` | SQL 长度/超时/行数/字节护栏 |
| 后端 | `tests/test_context_budget.py` | 70% 裁剪 |
| 后端 | `tests/test_summarization_event.py` | 85% 摘要 + `context_compressed` |
| 后端 | `tests/test_harness_assembly.py` | Agent 装配/指纹 |
| 后端 | `tests/test_sse_bridge_todos.py` | todo → plan/step_id |
| 后端 | `tests/test_knowledge_access.py` / `test_knowledge_archive.py` | 知识库 ACL/归档 |
| 后端 | `tests/test_plugins.py` / `test_skills_registry.py` / `test_embedding_config.py` / `test_context_window_default.py` / `test_wiki_ingest.py` | 能力/配置/Wiki |
| 前端 | `sdk/blocks.test.ts` / `history.test.ts` / `markdownNormalize.test.ts` / `provider.test.ts` | 纯函数与 SSE 协议 |

**门禁顺序（AGENTS.md）**

1. `npx tsc -b --pretty false` + `npm run build`
2. `npx vitest run`（记录 27 passed）+ `pytest tests/ -q`（记录 72 passed）
3. MCP 端到端（chrome-devtools + 真实 HTTP/SSE/DB）——**单测全绿不代表可用**
4. 真实流必须验证：`thread_id → reasoning? → tool_call → sql → result → token → usage → done`

Windows 构建：先把 `TEMP`/`TMP` 指到仓库内目录（如 `frontend-react/.esbuild-tmp`）；`node_modules/.vite` 删不掉时用 `Rename-Item` 移走。

---

## 8. 改动定位表

| 想改什么 | 先看哪里 | 同步修改 |
|---|---|---|
| 新增 SSE 事件 | `frontend-react/src/sdk/protocol.ts`、`backend/app/core/stream_protocol.py` | `sse_bridge.py`、`reducer.ts`、`stores/chat.ts`、`event_sourcing.py`、`history.ts`、测试 |
| 新增工具 | `backend/app/harness/tools/data_tools.py` | `tools/__init__.py`、`agent_factory.py`（工具列表/docstring）、测试；docstring 就是模型契约 |
| 改系统提示词/SOP | `backend/app/harness/agent_factory.py` | 指纹自动变化，无需重启；report/doc 片段分别改 |
| 改 SQL 安全策略 | `backend/app/core/security.py`、`approval_policy.py`、`harness/sql_gate.py` | `sql_gate_middleware.py`、`docs/advanced/security.md`、测试 |
| 改模型/provider | `backend/configs/llm_providers.json`、`core/llm.py` | `config_api.py`、前端 `stores/config.ts`；改 `llm.py` 后整进程重启 |
| 改上下文窗口/压缩 | `core/usage_metrics.py`、`harness/context_budget.py`、`middleware/context_compression.py` | `chat.py::_usage_window`、前端 `StatPopovers` |
| 改知识库 ACL | `knowledge/access.py`、`principal.py` | `knowledge_api.py`、`rag/retriever.py`、测试 |
| 加数据库方言 | `db/dialects/` | `db/session.py`、`agents/sql_coder.py`、`docs/advanced/database-access.md` |
| 加会话接口 | `api/v1/chat.py`、`core/event_sourcing.py` | 前端 `stores/chat.ts`、`api/client.ts`、`docs/api/chat-api.md` |
| 改前端视觉 | `theme/tokens.ts`、`index.css` | 只用 `<Icon>`；不新增图标库/分隔线；最小 12px |
| 改桌面端接入 | `api/client.ts`、`sdk/DataAgentProvider.ts`、`main.tsx` | API base、token 存储、Router；详见 `docs/DESKTOP_OPTIONS.md` |

---

## 9. 风险与已知坑

1. **HITL 同进程**：`core/hitl.py` 的 waiter 是进程内字典。多 worker/多副本会把审批打到错误进程。桌面端单进程反而天然规避。
2. **结果脱敏未接线**：`mask_sensitive_data()` 存在，但 Harness `run_sql` 未调用；文档不再宣称自动脱敏。
3. **写操作实际不可达**：SOP 很强，真实模型通常拒绝生成写 SQL，审批卡很少触发；这是“过度安全”，不是漏洞。
4. **`reasoning_effort` 上游支持未确认**：已按 `extra_body` 下发，DashScope 兼容模式是否接受需额度验证。
5. **`llm.py` reasoning 补丁在模块加载期执行**：改动后必须整进程重启。
6. **`enable_thinking` / `reasoning_effort` 必须走 `extra_body`**：放 `model_kwargs` 会让 openai SDK 抛 `unexpected keyword argument`。
7. **前端生成中判断用 `isGenerating`**：`isLoading` 也用于历史加载。
8. **`sql` 事件的 `sql`/`content` 双口径**：不要改回去，否则历史 SQL 卡会空。
9. **`reasoning` 必须合并连续片段**：否则历史碎成几十张卡。
10. **truststore 必须最早执行**：`app/main.py` 在任何网络库之前注入；否则 DashScope 新证书链会报 `Connection error.`。
11. **`vite preview` 代理默认 8000，dev 代理默认 8001**：联调时注意端口不一致。
12. **CORS 仅允许 5173**：桌面壳如果走自定义 origin，必须补 CORS 或走主进程代理。
13. **`BrowserRouter` + 相对 `/api/v1` + `localStorage` token**：这三处是桌面化最直接的改造点（自定义协议下 history 路由、相对路径、token 存储都会变）。

---

## 10. 桌面化落点（摘要）

结论先说：**可以做，而且不需要重写业务前端**。推荐先做 Electron 薄壳 + 远程/本地 FastAPI 后端，保留现有 React 工作台；具体三条路线、代码改造点、SCNet / DeepSeek Harness 桌面端参考见：

→ [`docs/DESKTOP_OPTIONS.md`](./DESKTOP_OPTIONS.md)
