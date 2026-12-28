# 运行时与流式协议

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/app/harness/stream_harness.py`、`backend/app/harness/sse_bridge.py`、`frontend-react/src/sdk/protocol.ts`、`backend/app/api/v1/chat.py`。
> 本文替代旧的「13 节点工作流详解」。旧文档已归档：`docs/archive/reference/2026-06-26-legacy-workflow-13node.md`。

## 1. 请求进入后的处理顺序

```text
1. 鉴权           JWT → user_name / user_type
2. 参数解析       mode / model / thinking / skills / mcp_servers / agents /
                  attachments / references / slots / command
3. 预算选择       data / doc：递归 40、墙钟 300s
                  report：递归 80、墙钟 600s
4. 能力装配       全局启用 ∩ 个人启用 ∩ 本轮显式选择
5. 写入事件       user_message（session_events）
6. 运行 Agent     deepagents 主循环（模型 ↔ 工具往返）
7. 事件桥接       Agent 事件 → SSE；同时落库最终态事件
8. 收尾           usage → done → title（异步）
```

`HARNESS_MODE=on` 时 `data/report/doc` 全部进入 `stream_harness.py`；`task` 仍走独立的 DeepAgent 生成器；`off` 才回退 legacy 图。

## 2. 模式语义

| 模式 | 入口 | SOP 差异 | 预算 |
|---|---|---|---|
| `data` | Harness | 查数、统计、对比、趋势；知识库问答并入 | 40 / 300s |
| `report` | Harness | 强制「摘要 / 证据链 / 建议」结构，先检索再写 | 80 / 600s |
| `doc` | Harness | 只在已上传文档范围内作答，检索不到就明确说未找到 | 40 / 300s |
| `task` | DeepAgent | 通用任务、Todo、子代理、Skills | 60 / 300s（`DEEPAGENT_*`） |

> 前端 UI 目前只暴露「分析 / 报告」两个入口（`ModeSwitcher.tsx`）；`doc`、`task` 后端保留兼容，旧会话值会回落到 `data`。

## 3. SSE 事件契约

事件为单行 `data: {...}\n\n`；`Content-Type: text/event-stream`。协议**只增不改**：新增事件必须先在 `frontend-react/src/sdk/protocol.ts` 与 `backend/app/core/stream_protocol.py` 同步常量。

| 事件 | 触发时机 | 关键字段 |
|---|---|---|
| `thread_id` | 流开始 | `thread_id` |
| `status` | 阶段状态 / 重试 / 审批结果 | `content`、`approval_state?` |
| `reasoning` | 模型思考增量 | `content`、`step_id` |
| `thinking` | 过程提示（legacy 节点完成） | `agent`、`phase`、`content` |
| `tool_call` | 模型发起工具调用 | `name`、`args`、`step_id` |
| `tool_result` | 工具返回 | `name`、`args`、`status`、`content` |
| `sql` | `run_sql` 成功后的富事件 | `sql`（前端兼容读 `sql \|\| content`） |
| `result` | 查询结果 | `data`、`columns` |
| `chart` | `make_chart` 产出配置 | `config`、`text` |
| `plan` | Todo 清单变化 | `steps`、`todos[{id,title,status}]` |
| `clarification` | 需要追问 | `text`、`options` |
| `approval_required` | SQL 闸门判定 `ask` | `sql`、`reason`、`purpose` |
| `quality_feedback` | 质量门反馈（legacy） | `feedback` |
| `node_started` | legacy 节点开始 | `agent`、`label` |
| `token` | 正文增量 | `content` |
| `usage` | 流末用量 | token 明细 + `context` 三段 |
| `context_compressed` | 上下文裁剪 / 摘要 | `stage`、`before_tokens`、`after_tokens` |
| `title` | 会话标题生成 | `content`、`thread_id`、`node_index` |
| `error` | 异常 | `error`、`code`、`recoverable` |
| `done` | 流结束 | — |

### 3.1 为什么 `sql` 同时有 `sql` 和 `content`

Harness 侧 `sse_bridge` 发 `sql` 字段，legacy 侧发 `content`。前端 reducer 统一取 `ev.sql || ev.content`；落库时取 `payload.content or payload.sql`，投影旧数据再从 `payload.sql` 兜底。**新增字段不要改这个兼容口径**，否则历史会话会丢 SQL 卡片。

### 3.2 `reasoning` 必须是增量

模型按 token 返回思考内容。落库前必须**合并连续片段**（`_es_flush` 已实现），否则历史里会变成几十张「两个字」的卡片；前端 `mapProjectedMessages` 也会合并相邻片段作为二次兜底。

### 3.3 `usage` 是扁平结构

```json
{
  "type": "usage",
  "input_tokens": 1234, "output_tokens": 567, "cached_tokens": 0,
  "uncached_input_tokens": 1234, "total_tokens": 1801,
  "cache_hit_ratio": 0, "estimated": true, "turns": 1, "steps": 4,
  "context": {
    "system_prompt": 800, "tool_defs": 1200, "messages": 3000,
    "window": 1000000, "used_pct": 0.5
  }
}
```

窗口优先级：`provider.context_window` > `settings.CONTEXT_WINDOW` > 默认 1,000,000。历史会话没有真实计量时，`chat.py` 现场估算并标 `estimated=true`。

### 3.4 `context_compressed`

- `stage=trim_tools`：70% 阈值，裁剪较早工具结果（保留最近 6 条原文，其余保留 240 字预览）。
- `stage=summarize`：85% 阈值，`EventedSummarizationMiddleware` 摘要较早历史；失败降级为确定性占位摘要，不阻断对话。
- `/compact` 手动压缩保留最近 6 条，完成后 `jump_to=end`，不调用主模型。

## 4. 一次典型流的时序

```text
thread_id
status            "正在分析…"
plan              todos 建立（多步任务）
tool_call         get_table_schema
tool_result       get_table_schema
tool_call         run_sql
sql               SELECT ...
result            rows / columns
tool_result       run_sql
tool_call         make_chart
chart             echarts config
tool_result       make_chart
token × N         正文（Markdown 流式）
usage
done
title             （done 之后异步）
```

写操作路径在 `run_sql` 前插入：

```text
tool_call(run_sql) → approval_required → [前端审批] → status → tool_result → ...
```

## 5. 流式稳定性约定

1. **心跳**：15s 无事件发 `: ping\n\n`。
2. **不能用 `wait_for` 直接包 `__anext__`**：超时会取消迭代任务，把 Agent 生成器腰斩，表现为「流干净退出、无 error」。现实现用 `asyncio.shield` + 持久任务，超时只发心跳。
3. **瞬时错误重试**：provider 连接类错误有限次重试；重试过程用 `status` 告知前端。
4. **墙钟熔断**：到点主动收尾并发 `done`，不留下悬挂连接。
5. **审批同进程**：`core/hitl.py` 的 waiter 是进程内字典；多 worker 前必须改造（见安全文档）。

## 6. 新增事件或字段的检查清单

- [ ] 在 `frontend-react/src/sdk/protocol.ts` 增加常量（不改旧常量）。
- [ ] 在 `backend/app/core/stream_protocol.py` 同步类型。
- [ ] `sse_bridge` 负责翻译，不把内部对象直接透出。
- [ ] 前端 `reducer.ts` 消费；非消息事件放 `stores/chat.ts`。
- [ ] 若需历史回放：`event_sourcing.py` 增加 `EventType` 与投影映射。
- [ ] 用真实 SSE 流验证：`thread_id → ... → usage → done` 完整，且取消/异常也能收尾。
