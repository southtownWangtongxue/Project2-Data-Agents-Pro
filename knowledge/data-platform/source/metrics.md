# DataAgent Pro 指标口径

本文档定义 DataAgent Pro 运营看板的基础指标。所有时间均按业务库 `created_at` 计算，时区以数据库会话时区为准。

## 会话数

统计周期内创建的会话数量。

```sql
select count(*) as session_count
from chat_sessions
where created_at >= :start_at
  and created_at < :end_at
  and archived = 0;
```

口径说明：

- 只统计 `archived=0` 的活跃会话；
- 按 `chat_sessions.created_at` 归属周期；
- 同一 `thread_id` 只计一次。

## 活跃用户数

统计周期内有会话记录的去重用户数。

```sql
select count(distinct user_name) as active_users
from chat_sessions
where created_at >= :start_at
  and created_at < :end_at
  and archived = 0;
```

口径说明：

- 以登录账号 `user_name` 去重；
- 不含仅有系统事件、没有会话的用户；
- 需要“登录活跃”时，改用 `da_sys_user.login_date`，不要与本指标混用。

## 问答轮次

统计周期内产生的问答节点数。

```sql
select count(*) as turn_count
from chat_nodes
where created_at >= :start_at
  and created_at < :end_at;
```

口径说明：

- 一行 `chat_nodes` 代表一轮用户提问；
- `node_index` 从 0 开始，不代表用户数；
- 追问、澄清也计一轮。

## 平均每会话轮次

```sql
select
  count(n.id) / nullif(count(distinct s.thread_id), 0) as avg_turns_per_session
from chat_sessions s
left join chat_nodes n on n.thread_id = s.thread_id
where s.created_at >= :start_at
  and s.created_at < :end_at
  and s.archived = 0;
```

口径说明：

- 分母是周期内创建的会话数；
- 分子是该批会话关联的全部 `chat_nodes`；
- 会话跨周期时，分子可能包含周期外轮次，报表需注明。

## 工具链事件数

统计周期内记录到 `tool_chain` 的事件数。

```sql
select count(*) as tool_chain_events
from session_events
where event_type = 'tool_chain'
  and created_at >= :start_at
  and created_at < :end_at;
```

口径说明：

- 该指标是**事件数**，不是工具调用次数；一个 `tool_chain` 事件可能包含多个工具；
- 若要精确统计工具调用，需要解析 `payload` 中的工具数组；
- 不要把 `sql` 事件计入工具链。

## 审批通过率

```sql
select
  sum(case when action = 'approve' then 1 else 0 end)
  / nullif(count(*), 0) as approval_rate
from approval_records
where created_at >= :start_at
  and created_at < :end_at;
```

口径说明：

- 分子为 `approve` 记录数；
- 分母为 `approve + reject` 总数；
- 无审批记录时返回 `null`，报表显示“—”，不要显示 0%。

## Wiki 发布版本数

```sql
select count(*) as published_versions
from kb_wiki_version
where status = 'published'
  and published_at >= :start_at
  and published_at < :end_at;
```

口径说明：

- 只统计成功发布版本；
- `superseded` 是历史版本，不重复计入；
- 失败版本 `failed` 不计入。

## 知识空间文档数

```sql
select
  s.slug,
  count(d.id) as document_count
from kb_space s
left join kb_document d
  on d.space_id = s.id
 and d.deleted_at is null
where s.status = 'active'
group by s.slug;
```

口径说明：

- 包含 `wiki` 与 `upload` 两类文档；
- 软删除文档不计入；
- 历史 Wiki 版本可能使同页出现多行，做“当前页数”时应加 `d.version = s.active_version or d.version = 'uploads'`。
