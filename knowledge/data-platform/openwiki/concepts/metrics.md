---
type: metric-definition
title: DataAgent Pro 指标口径
tags: [指标, 会话, 审批, 知识库]
generated:
  by: openwiki/0.7.2
  at: "2026-11-02T00:00:00Z"
sources:
  - repo://knowledge/data-platform/source/metrics.md
---

# DataAgent Pro 指标口径

所有时间按数据库 `created_at` 归属周期；报表必须写清起止时间和时区。

## 会话数

统计周期内创建的活跃会话数。

```sql
select count(*) as session_count
from chat_sessions
where created_at >= :start_at
  and created_at < :end_at
  and archived = 0;
```

口径：按 `chat_sessions.created_at` 归属，`archived=1` 不计。

## 活跃用户数

统计周期内有会话的去重用户数。

```sql
select count(distinct user_name) as active_users
from chat_sessions
where created_at >= :start_at
  and created_at < :end_at
  and archived = 0;
```

口径：以 `user_name` 去重；不是登录活跃，登录活跃应使用 `da_sys_user.login_date`。

## 问答轮次

统计周期内产生的 `chat_nodes` 行数。

```sql
select count(*) as turn_count
from chat_nodes
where created_at >= :start_at
  and created_at < :end_at;
```

口径：一轮用户提问计一次；追问、澄清也算一轮。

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

口径：分母是周期内创建的会话数；跨周期会话可能带入周期外轮次，报表需注明。

## 工具链事件数

```sql
select count(*) as tool_chain_events
from session_events
where event_type = 'tool_chain'
  and created_at >= :start_at
  and created_at < :end_at;
```

口径：这是事件数，不是工具调用次数；一个事件可能包含多个工具。

## 审批通过率

```sql
select
  sum(case when action = 'approve' then 1 else 0 end)
  / nullif(count(*), 0) as approval_rate
from approval_records
where created_at >= :start_at
  and created_at < :end_at;
```

口径：分子 `approve`，分母 `approve + reject`；无记录时显示“—”，不要显示 0%。

## Wiki 发布版本数

```sql
select count(*) as published_versions
from kb_wiki_version
where status = 'published'
  and published_at >= :start_at
  and published_at < :end_at;
```

口径：只统计成功发布；`superseded` 和 `failed` 不计。

## 知识空间文档数

```sql
select s.slug, count(d.id) as document_count
from kb_space s
left join kb_document d
  on d.space_id = s.id
 and d.deleted_at is null
where s.status = 'active'
group by s.slug;
```

口径：包含 Wiki 与上传文档；软删除不计；当前页数需限制 `d.version = s.active_version or d.version = 'uploads'`。
