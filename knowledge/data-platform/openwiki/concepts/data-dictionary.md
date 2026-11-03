---
type: data-dictionary
title: DataAgent Pro 数据字典
tags: [数据字典, 数据库, business_db]
generated:
  by: openwiki/0.7.2
  at: "2026-11-02T00:00:00Z"
sources:
  - repo://knowledge/data-platform/source/data-dictionary.md
---

# DataAgent Pro 数据字典

DataAgent Pro 的业务数据存放在 MySQL `business_db`。以下只列核心表，字段类型以当前 ORM/建表定义为准。

## 用户与认证

### da_sys_user

登录账号表，主键为 `user_name`。

| 字段 | 说明 |
|---|---|
| `user_name` | 登录账号，主键 |
| `password` | `sha256:salt:hash` 摘要，禁止在回答中回显 |
| `user_type` | `00=管理员`，`01=普通用户` |
| `nick_name` | 显示名 |
| `status` | `0=正常`，`1=禁用` |
| `del_flag` | `0=正常`，`1=已删除` |
| `login_ip` / `login_date` | 最后登录信息 |

## 会话与事件

### chat_sessions

一行代表一个聊天线程。

重要字段：`thread_id`、`user_name`、`title`、`goal`、`archived`、`created_at`、`updated_at`。

- `thread_id` 形如 `{user_name}:{uuid}`；
- `archived=1` 表示已归档，运营指标默认只统计 `archived=0`。

### chat_nodes

一行代表一轮用户提问。

重要字段：`thread_id`、`node_index`、`title`、`question`、`run_id`、`created_at`。

- `node_index` 从 0 开始；
- `run_id` 对应 LangGraph 运行，可用于关联 `session_events.run_id`。

### session_events

append-only 事件表。

重要字段：`thread_id`、`run_id`、`node_index`、`event_type`、`role`、`content`、`payload`、`created_at`。

`event_type` 取值包括：

```text
user_message / sql / result / analysis / chart / error / plan / clarification / tool_chain
```

## 知识库

### kb_space

知识空间：`personal/team/org`。

重要字段：`id`、`name`、`slug`、`type`、`owner_user`、`status`、`active_version`。

- `slug` 对应 `knowledge/<slug>/`；
- `active_version` 指向当前线上 Wiki 版本。

### kb_space_member

成员角色表：`space_id`、`user_name`、`role`。

角色顺序：`viewer < editor < publisher < owner`。

### kb_document

文档元数据，按版本保留：`space_id`、`source_type`、`source_uri`、`title`、`status`、`version`、`content_hash`、`generated_at`、`published_by`。

### kb_wiki_version

Wiki 发布版本：`version`、`commit_sha`、`source_hash`、`status`、`document_count`、`chunk_count`。

状态：`building/published/failed/superseded`。

### kb_audit

知识库审计：`space_id`、`actor`、`action`、`target_type`、`target_id`、`detail`、`created_at`。

## 审批与偏好

### approval_records

高危操作审批：`task_id`、`owner_user`、`action`、`comment`、`approver_user`、`created_at`。

### user_capability_prefs

个人能力启停：`user_name`、`kind`、`item_id`、`enabled`、`updated_at`。
