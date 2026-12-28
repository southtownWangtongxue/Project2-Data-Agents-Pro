# 项目交接

> **状态**：现行 · **最后核对**：2026-11-12
> 本文只保留“接手时现在需要知道的事”。2026-10 ~ 11 的完整编年史已归档：
> `docs/archive/handover/2026-11-02-handover-history.md`。
> 历史设计计划见 `docs/archive/plans/`；历史差距分析见 `docs/archive/reference/`。

## 1. 一句话

自然语言 → SQL → 执行 → 表格/图表 → 分析结论；核心安全原则是**读数据随意，改数据必批**。

后端 FastAPI + deepagents 0.7.32（Harness 主循环），前端 React 18.3 + Ant Design X 2.9，状态落 Redis（checkpointer，TTL 1h）+ MySQL + Milvus。

## 2. 当前真实状态

| 项 | 状态 | 证据 |
|---|---|---|
| 主路径 | `HARNESS_MODE=on`（`backend/configs/patch.json`） | `api/v1/chat.py` 分发 |
| `data/report/doc` | 走 `harness/stream_harness.py` | 同一 Agent，不同 SOP/预算 |
| `task` | 独立 DeepAgent 路径 | `chat.py::_stream_chat_deepagent` |
| legacy 13 节点 | 归档，仅 `HARNESS_MODE=off` 回退 | tag `legacy-graph-13node` |
| 工具 | `get_table_schema / run_sql / search_knowledge / retrieve_knowledge / make_chart` | `harness/tools/data_tools.py` |
| 中间件 | Todo / Filesystem 白名单 / 摘要 / 上下文裁剪 / SQL 闸门 | `harness/agent_factory.py` |
| 上下文 | 默认窗口 1M；70% 裁剪、85% 摘要；`/compact` | `harness/context_budget.py` |
| 可观测性 | `usage`（token + 三段上下文）、`context_compressed` | `core/usage_metrics.py` |
| 思考流 | `reasoning_content` 补丁已打通 | `core/llm.py`（改后需整进程重启） |
| 事件溯源 | `session_events` + 投影 + fork/trajectory/export | `core/event_sourcing.py` |
| 知识库 | 空间 RBAC + OpenWiki GitOps + 归档发布 | `knowledge/*` |
| 配置中心 | 模型 / 技能 / 插件 / MCP / 审批 / 个人偏好 | `api/v1/config_api.py` |
| 鉴权 | JWT；管理员 `user_type=00` | `api/v1/auth.py` |
| 测试 | 后端 72、前端 27 | `backend/tests`、`src/**/*.test.ts` |

## 3. 当前文档与代码的对应关系

| 想知道 | 看 |
|---|---|
| 系统由什么组成 | [架构设计](./guide/architecture.md) |
| 一次请求怎么跑、SSE 有哪些事件 | [运行时与流式协议](./guide/runtime.md) |
| 端点/字段/审批请求 | [对话与审批接口](./api/chat-api.md) |
| 登录与角色 | [API 鉴权](./api/introduction.md) |
| SQL 分类、档位、HITL | [安全机制](./advanced/security.md) |
| 数据库到底支持哪些 | [数据库接入](./advanced/database-access.md) |
| 改 Agent / 加工具 | [Agent 开发](./develop/agent-dev.md) |
| 改前端 | [前端开发](./develop/frontend-dev.md) |
| 文档怎么维护 | [文档系统设计](./develop/documentation.md) |

## 4. 已知缺口（按影响排序）

1. **HITL 同进程**：`core/hitl.py` 的 waiter 是进程内字典。单 worker 正常；多 worker / 多副本会把审批请求打到错误进程。扩容前必须改 Redis pub/sub 或粘性会话。
2. **结果脱敏未接线**：`mask_sensitive_data()` 存在，但 Harness `run_sql` 没有调用。文档不再宣称“自动脱敏”。
3. **写操作实际不可达**：SOP 极强，真实模型通常拒绝生成写 SQL；审批卡很少触发。这是“过度安全”，不是漏洞。是否放开需产品/安全决策。
4. **`reasoning_effort` 上游支持未确认**：已按 `extra_body` 下发；DashScope 兼容模式是否接受需在额度可用时验证，不支持时保持空值。
5. **L3 分层提示词 / L5 能力接缝**：flag 仍休眠。L3 需要先把 `PromptAssembler` 接进 `agent_factory`，不是“开个开关”。
6. **`task` 路径无心跳**：`_stream_chat_deepagent` 未补 15s 心跳，属低流量路径。
7. **上游额度/证书**：DashScope 免费额度可能随时耗尽；证书链问题已用 `truststore.inject_into_ssl()` 修复（`app/main.py` 最早期，勿在其前 import httpx/openai）。

## 5. 开发约定（踩坑总结）

- **不要重启用户的服务**：后端/前端进程由用户掌控；代码改动靠 `--reload`，配置改 `backend/configs/*.json`（watchdog 热更新）。
- **单测不是门禁**：本仓库多次出现“单测全绿但真实链路炸”。涉及流式/工具的改动必须走一次真实 SSE：
  `thread_id → reasoning? → tool_call → sql → result → token → usage → done`。
- **事件字段口径不要改回去**：
  - `sql` 事件前端取 `ev.sql || ev.content`；
  - 落库取 `payload.content or payload.sql`；
  - `reasoning` 落库前合并连续片段；
  - `usage` 是扁平结构，窗口优先级 provider > settings > 1M。
- **`core/llm.py` 的 reasoning 补丁在模块加载期执行**，改后必须整进程重启。
- **`enable_thinking` / `reasoning_effort` 必须走 `extra_body`**，放 `model_kwargs` 会让 openai SDK 抛 `unexpected keyword argument`。
- **前端生成中判断用 `store.isGenerating`**，不要用 `isLoading`。
- **工具 docstring 就是模型看到的接口规格**，改行为必须同步改 docstring。
- **文档随代码走**：改 SSE/路由/工具/配置，按 [文档系统设计](./develop/documentation.md) §5 的映射表同步。

## 6. 常用命令

```bash
# 后端（当前 72 passed）
cd backend
.venv/Scripts/python.exe -m pytest tests/ -q
uv run uvicorn app.main:app --reload --port 8001

# 前端（27 passed）
cd frontend-react
npx tsc -b --pretty false
npx vitest run
npm run build

# 文档站
cd docs
npm run docs:dev
npm run docs:build

# 热重载配置
curl -X POST http://localhost:8001/api/v1/config/patch/reload \
  -H "Authorization: Bearer <token>"

# 查看生效配置
curl http://localhost:8001/api/v1/config/effective \
  -H "Authorization: Bearer <token>"
```

## 7. 接下来需要决策的事（不是排期）

1. **写操作是否放开**：若不放开，第 2 层 SQL 闸门在真实模型下形同虚设；若放开，需要调整 SOP 并补多进程审批。
2. **是否投入 L3/L5**：两者都需要真实改造与收益评估，不建议为“完成路线图”而做。
3. **是否补结果脱敏**：如果业务库包含手机号/身份证，建议把 `mask_sensitive_data` 接进 `run_sql` 返回前，并加测试。

## 8. 历史材料索引

| 主题 | 位置 |
|---|---|
| 2026-10 ~ 11 编年史（前端重做、思考/计量、知识库、压缩、SQL 护栏） | `docs/archive/handover/2026-11-02-handover-history.md` |
| Harness 重构设计与实施计划 | `docs/archive/plans/2026-10-14-*` |
| 2026-10-10 差距分析 | `docs/archive/reference/2026-10-10-harness-landing-gap-analysis.md` |
| legacy 13 节点工作流 | `docs/archive/reference/2026-06-26-legacy-workflow-13node.md` |
| 2026-09 测试报告与架构专项 | `docs/archive/qa/` |
| 更早的需求/开发计划/审计 | `docs/archive/root/` |
