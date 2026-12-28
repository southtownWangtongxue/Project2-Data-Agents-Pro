---
type: data-model
title: 业务数据模型（business_db）
description: 汇总 business_db 中用户认证、会话与事件、知识库、审批与偏好四组共 11 张表的主键、枚举取值、软删除与 append-only 约束，并标注指标 SQL 与运维排障中最常见的易混淆点。
tags: [data-model, business-db, schema, enums, soft-delete, append-only, metrics, mermaid]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-28T03:07:14.186Z
sources:
  - id: openwiki-source-8037e2358a2c4f9b2c722a11
    resource: repo://AGENTS.md
  - id: openwiki-source-dea6972e3c9dce47582284c2
    resource: repo://architecture.md
  - id: openwiki-source-56ffe76c8ecb8fbe7adb2687
    resource: repo://data-dictionary.md
  - id: openwiki-source-bdf36067545858ef5735bc6f
    resource: repo://metrics.md
  - id: openwiki-source-1e070bd06f56236976f663d8
    resource: repo://sop.md
generated: { by: "openwiki/0.7.2", at: "2026-12-28T03:07:14.186Z" }
---

# 业务数据模型（business_db）

本页是 `business_db` 的字段级参考，覆盖 `data-dictionary.md` 中的全部 11 张表：用户与认证 1 张、会话与事件 3 张、知识库 5 张、审批与偏好 2 张。编写指标 SQL、排查线上问题、变更知识源前，以本页的**字段语义**（枚举、软删除、append-only、跨表连接键）为准。

> **证据边界**
> 本仓库只有知识源文档（`data-dictionary.md`、`metrics.md`、`sop.md`）、`architecture.md` 与一个 CI 工作流，**不含任何后端/DDL 源码**。因此本页所有字段类型、枚举取值与关系均为**文档已声明的设计**，无法在当前检出中核对真实建表语句或外键；下文凡涉及"保证"、"不变量"的表述，都应理解为文档约定的契约，而非代码强制执行的约束。

## 表清单与分组

| 分组 | 表 | 主键 | 角色 |
|---|---|---|---|
| 用户与认证 | `da_sys_user` | `user_name` | 登录账号、密码摘要、管理员标记 |
| 会话与事件 | `chat_sessions` | `id`（`thread_id` 业务键） | 聊天线程主表 |
| 会话与事件 | `chat_nodes` | `id` | 一轮用户提问（问答节点） |
| 会话与事件 | `session_events` | `id` | append-only 事件流 |
| 知识库 | `kb_space` | `id` | 知识空间，持 `active_version` 指针 |
| 知识库 | `kb_space_member` | `id` | 空间成员与角色 |
| 知识库 | `kb_document` | `id` | 文档元数据，**按版本保留多行** |
| 知识库 | `kb_wiki_version` | `id` | Wiki 发布版本，支持回滚 |
| 知识库 | `kb_audit` | `id` | 知识库审计日志 |
| 审批与偏好 | `approval_records` | `id` | 高危操作审批记录 |
| 审批与偏好 | `user_capability_prefs` | `id` | 用户能力（skill/plugin/agent/mcp）启停 |

## 用户与认证

### da_sys_user

`user_name`（varchar(30)）即登录账号**且为主键**，没有独立的数字用户 ID。

| 字段 | 语义要点 |
|---|---|
| `password` | `sha256:salt:hash` 三段格式的密码摘要，盐内嵌在字段里；不要在任何知识源里引用真实值 |
| `user_type` | `00`=管理员，`01`=普通用户。`00` 是**跨空间兜底权限**的来源 |
| `status` | `0`=正常，`1`=禁用（禁用属于账号状态，不等于删除） |
| `del_flag` | `0`=正常，`1`=已删除（**软删除**：行仍在表里） |
| `login_ip` / `login_date` | 最后一次登录 IP 与时间，`login_date` 是 varchar(20) 而非 datetime |

**易混淆点："登录活跃"与"活跃用户"是两套口径。** `da_sys_user.login_date` 只记录最后一跳登录时间，天然没有历史；而指标中的「活跃用户数」来自 `chat_sessions.user_name` 去重，两者不可互换或相加。需要"登录活跃"口径时必须显式声明改用 `login_date`。

**易混淆点：`da_sys_user` ≠ `sys_user`。** 数据字典明确「登录账号表，与业务库既有 `sys_user` 区分」。`sys_user` 在当前知识源中**没有任何字段定义**，只是一个已存在的同名/近名表。因此：写 SQL 时不要省略 `da_` 前缀，不要假设两张表的主键或 `user_type` 编码一致，也不要凭 `sys_user` 的习惯推断 `da_sys_user` 有数字用户 ID。

## 会话与事件

### chat_sessions

一行 = 一个聊天线程。

- `id` 是自增主键，但**跨表连接实际走 `thread_id`**（`chat_nodes.thread_id`、`session_events.thread_id`）。
- `thread_id` 形如 `{user_name}:{uuid}`，即**前段内嵌了所属用户**——这是排查"线程归属"问题时的第一手线索，也意味着 `thread_id` 在库层面已经编码了归属关系。
- `goal` 是会话长期目标，可为空（LLM/用户维护，文本）。
- `archived`：`1`=归档，`0`=活跃。**指标口径普遍只统计 `archived = 0`**（会话数、活跃用户数、平均每会话轮次都带这个条件）；归档会话不计入任何会话类指标。
- `created_at` / `updated_at` 是周期归属的判定字段。

### chat_nodes

一行 = 一轮用户提问。`node_index` 从 0 开始标轮次。

- `chat_sessions` 不维护轮次计数器之类的汇总列，轮次只能靠 `chat_nodes` 行数得到，所以「问答轮次」指标是 `count(*)`；
- `node_index` 是**从 0 开始的轮次序号**（第一轮为 0），因此**不能当作节点计数或用户数**；追问、澄清也各占一轮；
- `run_id` 指向 LangGraph 运行实例，是节点 ↔ 运行 ↔ 事件三者之间的关联键；
- `question` 是用户问题的**摘要**（不是完整原文），完整文本在 `session_events.content`。

### session_events

**append-only** 事件表，用于会话恢复、审计与事件溯源。文档没有定义任何更新/删除路径；变更知识源或排查时把它当作不可变日志。

- `event_type` 枚举：`user_message`、`sql`、`result`、`analysis`、`chart`、`error`、`plan`、`clarification`、`tool_chain`；
- `role` 枚举：`user`、`assistant`、`system`；
- `payload` 是 **JSON 字符串**存结构化载荷——因此"精确统计工具调用次数"必须先解析 `payload` 里的工具数组，不能直接 `count(*)`；
- `tool_chain` 事件是**事件数**而非工具调用次数（一条事件可能含多个工具），且 `sql` 事件不得计入工具链。

### 关联关系

```mermaid
erDiagram
    da_sys_user ||--o{ chat_sessions : "user_name 归属"
    da_sys_user ||--o{ kb_space_member : "user_name 成员"
    da_sys_user ||--o{ user_capability_prefs : "user_name 偏好"
    da_sys_user ||--o{ approval_records : "owner_user 与 approver_user"
    chat_sessions ||--|{ chat_nodes : "thread_id"
    chat_sessions ||--|{ session_events : "thread_id"
    chat_nodes ||--o{ session_events : "run_id 与 node_index"
    kb_space ||--o{ kb_space_member : "space_id"
    kb_space ||--o{ kb_wiki_version : "space_id"
    kb_space ||--o{ kb_document : "space_id"
    kb_space ||--o{ kb_audit : "space_id"
    kb_wiki_version ||--o{ kb_document : "space_id 加 version"
```

图说明：会话组的连接键是 `thread_id`（`chat_sessions.id` 不是连接键），知识库组的连接键统一是 `space_id`；`kb_space.active_version` 与 `kb_document.version` 之间的指向是**文档约定的指针关系**，不在图上的连线上重复表达。

## 知识库

### kb_space

- `id` varchar 是空间 ID；`slug` 是**唯一短标识，对应 Wiki 目录名**——入库时按 slug 定位目录，检索时按 `space_id` 过滤；
- `type` 枚举：`personal` / `team` / `org`；
- `status` 枚举：`active` / `archived`（归档空间不参与统计，如「知识空间文档数」要求 `s.status = 'active'`）；
- `owner_user` 是所有者账号；
- `active_version` 是**当前线上 Wiki 版本**，即线上检索实际命中的版本指针。

### kb_space_member

- `role` 枚举：`viewer` / `editor` / `publisher` / `owner`；
- 成员与空间通过 `space_id` 关联，成员账号是 `user_name`（与 `da_sys_user.user_name` 同域）；
- 权限模型（个人空间仅本人、team 按角色、org 所有登录用户只读、`user_type=00` 跨空间兜底）见[知识空间、权限与检索隔离](knowledge-spaces-and-acl.md)；
- 变更成员写 `kb_audit`。

### kb_document

**按版本保留**的文档元数据 —— 这是本组最容易踩坑的一张表。

| 字段 | 语义要点 |
|---|---|
| `source_type` | `wiki` / `upload`，说明检索库里同时有 Wiki 生成内容与用户上传文档 |
| `source_uri` | Wiki 页面路径或上传文件名 |
| `status` | `draft` / `published` / `archived` / `stale` |
| `version` | Wiki 版本号 **或字面量 `uploads`** |
| `content_hash` | 内容摘要，用于判定同页内容是否变化 |
| `deleted_at` | **软删除时间**，`is null` 表示未删除 |

**易混淆点：同一页会因为版本不同产生多行。** 统计"当前页数"必须附加 `d.version = s.active_version or d.version = 'uploads'`；否则历史版本行会重复计入。而"知识空间文档数"这一指标**不**加该条件，口径上是包含全部版本的，只是排除软删除（`d.deleted_at is null`）——两个口径的差别是有意的，不要互相"修正"。

**易混淆点：`status` 与 `deleted_at` 是两套正交的状态位。** 只有 `deleted_at is not null` 才算被删除；`status = 'archived'` 或 `'stale'` 的文档仍然存在于表里。

### kb_wiki_version

Wiki 发布版本，支持回滚。

- `status` 四值：`building` / `published` / `failed` / `superseded`；
- `version` + `commit_sha` 一次 GitOps 发布对应一行并钉到具体 Git 提交；`source_hash` 是源内容摘要；
- `document_count` / `chunk_count` 回填页数与片段数；
- `published_by` / `published_at` 是发布人/时间，「Wiki 发布版本数」指标按 `published_at` 归属周期；
- **只统计 `status = 'published'`**：`superseded` 是历史版本（不重复计入），`failed` 未成功（不计入）。

**易混淆点：`status` 与 `kb_space.active_version` 不是同一件事。** 一个空间可以有多行 `published` 版本，但只有一个 `active_version` 指向线上生效的那一行；回滚只是重新指向 `active_version`，不产生新版本行。版本状态流转与发布失败保持旧版本的行为见[知识库端到端架构与发布入库链路](../architecture/publish-and-ingest-pipeline.md)。

### kb_audit

知识库审计日志，write-only 追加语义。

- `actor`（操作人）、`action`（发布/回滚/成员/文档操作）、`target_type` + `target_id`（操作对象）、`detail`（JSON 详情）、`created_at`；
- 文档约定：**发布、回滚、成员与文档变更全部写 `kb_audit`**，事故处置同样要求留痕；
- 排查发布事故时，`kb_audit` 与 `kb_wiki_version` 应交叉查看：前者给"谁在什么时候做了什么动作"，后者给"版本此刻的状态"。

## 审批与偏好

### approval_records

高危操作审批记录。

- `task_id` 是审批任务 ID（Agent 发出 `approval_required` 时的任务标识），不是自增 `id`；
- `action` 枚举只有两个值：**`approve` / `reject`**；
- `owner_user` 是任务所有者，`approver_user` 是**实际审批人**——两者必须是不同的人（审批人不得批准自己的高危操作），这是文档约定的人工约束，表结构本身不禁止同值；
- `comment` 是审批意见（`reject` 时记录原因）。

**易混淆点：「审批通过率」的分母是 `approve + reject` 的合计行数**，分子是其中 `approve` 的行数；无审批记录时 `nullif(count(*), 0)` 使结果返回 `NULL`，报表显示"—"而不是 0%，修改 SQL 时不要把它改成 0 或 coalesce 成 0。风险分级与审批流程见[高危 SQL 分级与审批流程](../operations/high-risk-sql-approval.md)。

### user_capability_prefs

用户能力偏好，控制个人维度的能力启停。

- `kind` 枚举：`skill` / `plugin` / `agent` / `mcp`；`item_id` 是能力 ID；`enabled`：`1`=启用、`0`=停用；
- 键为 (`user_name`, `kind`, `item_id`)，`updated_at` 记录变更时间；
- **易混淆点：`enabled = 0` 表示"用户主动停用"，与"能力不存在/无权限"是不同事实。** 排查"某个 skill 用不了"时要区分个人停用（本表）与空间 ACL（`kb_space_member`）。

## 跨表口径要点（写 SQL 前先看）

1. **连接键不统一**：会话组走 `thread_id`，知识库组走 `space_id`，用户维走 `user_name`。`chat_sessions.id` 与 `kb_space.slug` 都不是连接键。
2. **周期归属有三个不同锚点**：会话/节点/事件按 `created_at`，Wiki 版本按 `published_at`，审计与审批按 `created_at`。时区以数据库会话时区为准。
3. **"活跃"被多张表各定义一次**：`chat_sessions.archived = 0`、`kb_space.status = 'active'`、`kb_document.status` 中的 `archived`、`da_sys_user.status` 的 `0/1`、`user_capability_prefs.enabled` 的 `1/0`——五个取值编码方向不同（有的 1 为归档、有的 1 为启用），不要跨表套用。
4. **软删除有三处**：`da_sys_user.del_flag`、`kb_document.deleted_at`，以及 `kb_space.status = 'archived'`（归档而非删除）。
5. **append-only 表**：`session_events`、`kb_audit`——不要在这些表上设计回填或更新逻辑。
6. **跨周期偏差**：「平均每会话轮次」的分母是周期内创建的会话，分子是该批会话关联的全部 `chat_nodes`；分母把 `created_at` 限在周期内，分子没有，所以跨周期的会话可能把周期外轮次算进来，报表需注明。
7. **版本使页数膨胀**：涉及 `kb_document` 的任何"文档数/页数"统计，先决定是否需要 `version = active_version or version = 'uploads'` 过滤。
8. **`approval_records` 与 `kb_audit` 不是同一类日志**：前者记录单次高危操作审批的结论（`approve`/`reject`），后者记录知识库侧的变更动作（发布/回滚/成员/文档）；两者没有共享的关联键，不要尝试 join。

指标 SQL 与逐条口径说明见[指标口径与统计 SQL](metric-definitions.md)。

## 变更本页时的注意事项

- 新增或修改任何枚举取值（`event_type`、`role`、`kb_document.status`、`kb_wiki_version.status`、成员 `role`、能力 `kind`）时，必须同步检查 `metrics.md` 里的过滤条件是否仍然成立——口径失真是静默的，不会报错。
- 修改 `kb_space.active_version` 或 `kb_document.version` 的语义会直接影响"当前页数"与检索召回，属于破坏性变更，须同时更新发布/回滚与入库侧文档。
- 本页是**生成物**：编辑对象是 `data-dictionary.md` / `metrics.md`，改完后由 OpenWiki 重新生成，不要手工修改 `openwiki/` 下的页面。

## 相关页面

- [知识库端到端架构与发布入库链路](../architecture/publish-and-ingest-pipeline.md)：`kb_wiki_version` 状态迁移与 `active_version` 切换。
- [知识空间、权限与检索隔离](knowledge-spaces-and-acl.md)：`kb_space.type`、`kb_space_member.role` 与 `da_sys_user.user_type` 的权限含义。
- [指标口径与统计 SQL](metric-definitions.md)：基于本页字段的 8 个指标 SQL 与口径边界。
- [高危 SQL 分级与审批流程](../operations/high-risk-sql-approval.md)：`approval_records` 的写入时机与审批约束。
