# 对话与审批接口

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/app/api/v1/chat.py`、`approve.py`、`export.py`、`frontend-react/src/sdk/protocol.ts`。
> SSE 事件语义与时序见 [运行时与流式协议](../guide/runtime.md)。

## 1. 流式对话

### `POST /api/v1/chat/completions`

需要 `Authorization: Bearer <token>`，返回 `text/event-stream`。

#### 请求体

```json
{
  "messages": [{ "role": "user", "content": "统计各表的数据量" }],
  "stream": true,
  "thread_id": "admin:uuid",
  "mode": "data",
  "model": "qwen3.8-flash",
  "thinking": true,
  "web_search": true,
  "skills": [],
  "mcp_servers": [],
  "agents": [],
  "command": null,
  "attachments": [],
  "references": [],
  "slots": {}
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `messages` | 是 | 对话消息；最后一条为用户本轮问题 |
| `thread_id` | 否 | 复用会话时传入；不传则新建 |
| `mode` | 否 | `data` / `report` / `doc` / `task`，默认 `data` |
| `model` | 否 | provider id；为空用默认启用模型 |
| `thinking` | 否 | 是否允许推理并展示思考内容 |
| `web_search` | 否 | 联网搜索开关（默认 `true`） |
| `skills` / `mcp_servers` / `agents` | 否 | 本轮显式启用的能力；与全局、个人偏好取交集 |
| `attachments` | 否 | `POST /files` 返回的 file_id 列表 |
| `references` | 否 | `[{type,id,label}]`，表/知识库/文件引用 |
| `slots` | 否 | 输入模板词槽值 |
| `command` | 否 | 斜杠命令 id；`compact` 触发手动上下文压缩 |

> `mode=doc` / `task` 仍可用，但前端 UI 已收敛为「分析 / 报告」两个入口。

#### 事件格式

```text
data: {"type":"thread_id","thread_id":"admin:uuid"}

data: {"type":"token","content":"共查询到","step_id":2}
```

15 秒无事件会发送 SSE 注释行 `: ping`，用于保活。

#### 事件类型

| 类型 | 关键字段 | 说明 |
|---|---|---|
| `thread_id` | `thread_id` | 会话标识 |
| `status` | `content`、`approval_state?` | 阶段提示 / 重试 / 审批结果 |
| `reasoning` | `content`、`step_id` | 思考增量 |
| `thinking` | `agent`、`phase`、`content` | legacy 节点过程提示 |
| `tool_call` | `name`、`args`、`step_id` | 工具入参 |
| `tool_result` | `name`、`args`、`status`、`content` | 工具返回摘要 |
| `sql` | `sql`（兼容 `content`） | 已执行的 SQL |
| `result` | `data`、`columns` | 查询结果 |
| `chart` | `config`、`text` | ECharts 配置 |
| `plan` | `steps`、`todos` | 执行清单 |
| `clarification` | `text`、`options` | 追问 |
| `approval_required` | `sql`、`reason`、`purpose` | 等待审批 |
| `quality_feedback` | `feedback` | legacy 质量门 |
| `node_started` | `agent`、`label` | legacy 节点进度 |
| `token` | `content` | 正文增量 |
| `usage` | token 明细 + `context` | 流末用量 |
| `context_compressed` | `stage`、`before_tokens`、`after_tokens` | 上下文压缩 |
| `title` | `content`、`thread_id`、`node_index` | 标题（`done` 后异步） |
| `error` | `error`、`code`、`recoverable` | 异常 |
| `done` | — | 流结束 |

#### 典型时序（数据分析）

```text
thread_id → status → plan? → tool_call(get_table_schema) → tool_result
→ tool_call(run_sql) → sql → result → tool_result
→ tool_call(make_chart)? → chart? → tool_result?
→ token × N → usage → done → title
```

## 2. 审批

### `POST /api/v1/approve`

> 路径为 `/api/v1/approve`（`approve.py` 的 router prefix）。前端 `stores/chat.ts` 已同步改为 `/approve`（2026-11-12 修复并用真实 SSE + 审批端点验证）。

请求：

```json
{
  "task_id": "admin:uuid",
  "action": "approve",
  "comment": "确认安全",
  "edited_sql": ""
}
```

| 字段 | 说明 |
|---|---|
| `task_id` | 即对话流返回的 `thread_id` |
| `action` | `approve` / `reject` / `edit` |
| `comment` | 审批意见 |
| `edited_sql` | 仅 `action=edit` 时允许且必填 |

校验规则（schema 层）：

- `approve` / `reject` 携带 `edited_sql` → `422`；
- `edit` 不带 `edited_sql` → `422`。

这保证审批回传通道无法夹带任意 SQL。审批结果写入 `approval_records`，并通过 `status` 事件回戳前端审批卡。

### 审批策略

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/v1/approve/policy` | 读取当前档位 |
| `PUT` | `/api/v1/approve/policy` | 修改档位（管理员） |
| `GET` | `/api/v1/approve/records` | 审批审计列表 |

档位：`read_only` / `workspace_write` / `full_access`。只读查询始终放行；写类 SQL 默认进入 `ask`。

## 3. 会话管理

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/v1/chat/sessions` | 会话列表（`limit` / `offset` / `archived`） |
| `GET` | `/api/v1/chat/sessions/{thread_id}` | 会话详情（事件投影优先，Redis 回退） |
| `PATCH` | `/api/v1/chat/sessions/{thread_id}` | 重命名 |
| `PATCH` | `/api/v1/chat/sessions/{thread_id}/archive` | 归档 / 恢复（前端暂不展示） |
| `DELETE` | `/api/v1/chat/sessions/{thread_id}` | 删除（MySQL + Redis） |
| `GET` / `PUT` | `/api/v1/chat/sessions/{thread_id}/goal` | 会话长期目标 |
| `GET` | `/api/v1/chat/sessions/{thread_id}/export` | 导出 JSONL 事件 |
| `GET` | `/api/v1/chat/sessions/{thread_id}/trajectory` | 事件轨迹 |
| `GET` | `/api/v1/chat/sessions/{thread_id}/derived-messages` | 投影消息 |
| `POST` | `/api/v1/chat/sessions/{thread_id}/fork` | 从事件日志分叉 |

### 会话详情返回

```json
{
  "thread_id": "admin:uuid",
  "title": "统计各表数据量",
  "messages": [
    { "role": "user", "type": "text", "content": "统计各表的数据量", "turn_index": 0 },
    { "role": "assistant", "type": "text", "content": "...", "turn_index": 0 }
  ],
  "nodes": [{ "index": 0, "title": "统计各表数据量", "question": "..." }]
}
```

`turn_index` 来自 `session_events.node_index`，前端据此显示「第 N/M 轮」。旧数据没有该字段时平铺展示。

## 4. 中断与其它

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/v1/chat/cancel` | 中断当前生成 |
| `GET` | `/api/v1/chat/suggestions` | 建议问题 |
| `POST` | `/api/v1/export/csv` | 导出 CSV |
| `POST` | `/api/v1/export/excel` | 导出 Excel |
| `POST` | `/api/v1/files` | 上传附件（≤20MB） |
| `POST` | `/api/v1/files/longtext` | 长文本转附件 |

## 5. 配置与能力

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/v1/config/effective` | 当前生效配置（含来源） |
| `POST` | `/api/v1/config/patch/reload` | 重载 `patch.json` |
| `GET` | `/api/v1/config/llm` | 模型列表 |
| `POST` | `/api/v1/config/llm` | 新增模型 |
| `PATCH` | `/api/v1/config/llm/{id}/runtime` | 上下文窗口 / 思考强度 |
| `GET` | `/api/v1/config/capabilities?mode=` | Skill / MCP / 模板 / 引用源聚合 |
| `GET` | `/api/v1/config/skills` | 技能目录（三源合并） |
| `GET` | `/api/v1/config/plugins` | 插件目录 |
| `GET` | `/api/v1/config/mcp` | MCP 服务 |
| `GET` | `/api/v1/config/commands` | 斜杠命令 |
| `GET` / `PUT` | `/api/v1/config/preferences` | 个人能力启停 |

## 6. 知识库

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/v1/knowledge/spaces` | 可访问空间及角色 |
| `POST` | `/api/v1/knowledge/spaces` | 创建 team / org 空间 |
| `GET` / `POST` / `DELETE` | `/api/v1/knowledge/spaces/{id}/members` | 成员管理 |
| `GET` / `POST` | `/api/v1/knowledge/spaces/{id}/documents` | 文档列表 / 上传 |
| `POST` | `/api/v1/knowledge/spaces/{id}/publish-wiki` | 发布本地目录 |
| `POST` | `/api/v1/knowledge/spaces/by-slug/{slug}/publish-wiki/archive` | CI 上传 zip |
| `POST` | `/api/v1/knowledge/spaces/{id}/rollback` | 切换 `active_version` |
| `GET` | `/api/v1/knowledge/spaces/{id}/versions` | 版本历史 |
| `GET` | `/api/v1/knowledge/spaces/{id}/audit` | 审计 |
| `POST` | `/api/v1/knowledge/search` | ACL 过滤检索 |

检索响应：

```json
{
  "hits": [
    {
      "snippet": "会话数统计周期内创建的活跃会话数...",
      "score": 0.645,
      "source_type": "wiki",
      "citation": "wiki:concepts/metrics.md#会话数"
    }
  ]
}
```

CI 发布使用 `X-Publish-Token`，不要使用管理员 JWT。归档接口限制 30MB / 2000 文件 / 解压 100MB，并拒绝路径穿越。
