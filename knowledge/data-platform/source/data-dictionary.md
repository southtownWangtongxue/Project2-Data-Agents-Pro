# DataAgent Pro 数据字典

本文档描述 DataAgent Pro 自身业务库 `business_db` 的核心表、字段和关系，供数据问答、指标口径和运维排障使用。

## 用户与认证

### da_sys_user

登录账号表，与业务库既有 `sys_user` 区分。

| 字段 | 类型 | 说明 |
|---|---|---|
| `user_name` | varchar(30) | 登录账号，主键 |
| `password` | varchar(200) | `sha256:salt:hash` 密码摘要 |
| `user_type` | varchar(10) | `00=管理员`，`01=普通用户` |
| `nick_name` | varchar(50) | 显示名 |
| `status` | varchar(1) | `0=正常`，`1=禁用` |
| `del_flag` | varchar(1) | `0=正常`，`1=已删除` |
| `login_ip` | varchar(50) | 最后登录 IP |
| `login_date` | varchar(20) | 最后登录时间 |

## 会话与事件

### chat_sessions

会话主表，一行代表一个聊天线程。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 自增主键 |
| `thread_id` | varchar | `{user_name}:{uuid}` |
| `user_name` | varchar | 所属用户 |
| `title` | varchar | LLM 生成的会话标题 |
| `goal` | text | 会话长期目标，可为空 |
| `archived` | tinyint | `1=归档`，`0=活跃` |
| `created_at` / `updated_at` | datetime | 创建/更新时间 |

### chat_nodes

会话内的问答节点，一行代表一轮用户提问。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 自增主键 |
| `thread_id` | varchar | 所属会话 |
| `node_index` | int | 轮次，从 0 开始 |
| `title` | varchar | 本轮标题 |
| `question` | text | 用户问题摘要 |
| `run_id` | varchar | LangGraph 运行 ID |
| `created_at` | datetime | 创建时间 |

### session_events

append-only 事件表，用于会话恢复、审计和事件溯源。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 自增主键 |
| `thread_id` | varchar | 所属会话 |
| `run_id` | varchar | 本轮运行 ID |
| `node_index` | int | 轮次 |
| `event_type` | varchar | `user_message/sql/result/analysis/chart/error/plan/clarification/tool_chain` |
| `role` | varchar | `user/assistant/system` |
| `content` | text | 文本内容 |
| `payload` | text | JSON 字符串，存结构化载荷 |
| `created_at` | datetime | 事件时间 |

## 知识库

### kb_space

知识空间，支持 `personal/team/org` 三类。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | varchar | 空间 ID |
| `name` | varchar | 空间名称 |
| `slug` | varchar | 唯一短标识，对应 Wiki 目录名 |
| `type` | varchar | `personal/team/org` |
| `owner_user` | varchar | 所有者 |
| `status` | varchar | `active/archived` |
| `active_version` | varchar | 当前线上 Wiki 版本 |
| `created_at` / `updated_at` | datetime | 时间戳 |

### kb_space_member

空间成员与角色。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 自增主键 |
| `space_id` | varchar | 空间 ID |
| `user_name` | varchar | 成员账号 |
| `role` | varchar | `viewer/editor/publisher/owner` |
| `created_at` | datetime | 加入时间 |

### kb_document

知识文档元数据，按版本保留。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | varchar | 文档 ID |
| `space_id` | varchar | 所属空间 |
| `source_type` | varchar | `wiki/upload` |
| `source_uri` | varchar | Wiki 页面路径或上传文件名 |
| `title` | varchar | 文档标题 |
| `status` | varchar | `draft/published/archived/stale` |
| `version` | varchar | Wiki 版本或 `uploads` |
| `content_hash` | varchar | 内容摘要 |
| `generated_at` | varchar | OpenWiki 生成时间 |
| `published_by` / `published_at` | varchar/datetime | 发布人与时间 |
| `created_by` / `created_at` | varchar/datetime | 创建信息 |
| `deleted_at` | datetime | 软删除时间 |

### kb_wiki_version

Wiki 发布版本，支持回滚。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 自增主键 |
| `space_id` | varchar | 空间 ID |
| `version` | varchar | 版本号 |
| `commit_sha` | varchar | 对应 Git commit |
| `source_hash` | varchar | 源内容摘要 |
| `status` | varchar | `building/published/failed/superseded` |
| `document_count` / `chunk_count` | int | 页数/片段数 |
| `published_by` / `published_at` | varchar/datetime | 发布信息 |

### kb_audit

知识库审计日志。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 自增主键 |
| `space_id` | varchar | 空间 ID |
| `actor` | varchar | 操作人 |
| `action` | varchar | 发布/回滚/成员/文档操作 |
| `target_type` / `target_id` | varchar | 操作对象 |
| `detail` | text | JSON 详情 |
| `created_at` | datetime | 操作时间 |

## 审批与偏好

### approval_records

高危操作审批记录。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 自增主键 |
| `task_id` | varchar | 审批任务 ID |
| `owner_user` | varchar | 任务所有者 |
| `action` | varchar | `approve/reject` |
| `comment` | text | 审批意见 |
| `approver_user` | varchar | 实际审批人 |
| `created_at` | datetime | 审批时间 |

### user_capability_prefs

用户能力偏好，控制 skill/plugin/agent/mcp 的个人启停。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | int | 自增主键 |
| `user_name` | varchar | 用户 |
| `kind` | varchar | `skill/plugin/agent/mcp` |
| `item_id` | varchar | 能力 ID |
| `enabled` | tinyint | `1=启用`，`0=停用` |
| `updated_at` | datetime | 更新时间 |
