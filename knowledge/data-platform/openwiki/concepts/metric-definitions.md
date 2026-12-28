---
type: metrics-reference
title: 指标口径与统计 SQL
description: 汇总 DataAgent Pro 运营看板的 8 个基础指标的统计 SQL 与口径边界，覆盖时间窗口约定、归档与软删除排除项、tool_chain 事件数语义、跨周期分子偏差，以及 null 指标显示为“—”的报表约定。
tags: [metrics, sql, semantics, reporting, business-db, timezone, null-handling]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-28T03:07:14.186Z
sources:
  - id: openwiki-source-56ffe76c8ecb8fbe7adb2687
    resource: repo://data-dictionary.md
  - id: openwiki-source-bdf36067545858ef5735bc6f
    resource: repo://metrics.md
  - id: openwiki-source-1e070bd06f56236976f663d8
    resource: repo://sop.md
generated: { by: "openwiki/0.7.2", at: "2026-12-28T03:07:14.186Z" }
---

# 指标口径与统计 SQL

本页是运营看板 8 个基础指标的**唯一定义处**：每个指标给出统计 SQL、周期归属锚点，以及排查口径失真时必须记住的排除项与已知偏差。字段级语义见[业务数据模型（business_db）](business-data-model.md)，本页不重复字段定义。

> **证据边界**
> 本仓库只承载知识源文档（`metrics.md`、`data-dictionary.md`、`sop.md`）与生成物，**不含任何后端或建表 DDL 源码**。因此下文的 SQL 与口径都是**文档已声明的定义**，无法在当前检出中核对真实表结构与执行计划；「指标口径以 `metrics.md` 为准」是文档约定。
> 另注：`sop.md` 要求 PR 由至少一名 `publisher` 评审，其中一条检查项就是「指标 SQL 是否能在只读库执行」——本页所有指标均为**只读聚合查询**，不含任何写入。

## 通用约定（先读再改任何口径）

1. **周期一律是左闭右开 `[start_at, end_at)`**：`created_at >= :start_at and created_at < :end_at`。不要写成 `between`（会把 `end_at` 当天的零点算进来），也不要用 `date(...)` 包裹字段（既破坏索引，也会引入时区二次换算）。
2. **时区以数据库会话时区为准**。`metrics.md` 明确所有时间均按业务库 `created_at` 计算，时区取数据库会话时区——因此**同一份 SQL 在不同会话时区下会得出不同的日/周切分**，跨系统对账时必须先对齐会话时区。
3. **周期归属锚点不统一**：会话/节点/事件按 `created_at`，Wiki 版本按 `published_at`，审批按 `created_at`。用错锚点会得到"看起来合理但整体偏移"的数字。
4. **「活跃」在不同表有不同编码**：`chat_sessions.archived = 0`、`kb_space.status = 'active'` 与 `kb_document.status` 的 `archived` 值方向相反（有的 1 为归档、有的 `'archived'` 是一个状态字符串）。不要把某个表的「活跃」谓词套用到另一张表。
5. **软删除用 `is null` 判断**：`kb_document.deleted_at is null`、`da_sys_user.del_flag = '0'`。`status = 'archived'` 或 `'stale'` 的文档仍在表里，不算被删除。
6. **零分母返回 `NULL`**：所有比率型指标都用 `nullif(x, 0)` 保护。**无数据时报表显示“—”而不是 `0%`**，不要 `coalesce` 成 0，也不要让报表层把 `NULL` 渲染成 0。
7. **修改口径时的同步义务**：口径变更必须同时改 `metrics.md`（定义）与 `data-dictionary.md`（字段语义）；若改动涉及新增或变更枚举取值（`event_type`、`kb_wiki_version.status`、`kb_document.version` 等），这些过滤条件不会报错、只会**静默失真**。

## 指标与周期锚点总览

| # | 指标 | 主表 | 周期锚点 | 关键过滤 | 无数据时 |
|---|---|---|---|---|---|
| 1 | 会话数 `session_count` | `chat_sessions` | `created_at` | `archived = 0` | 0 |
| 2 | 活跃用户数 `active_users` | `chat_sessions` | `created_at` | `archived = 0`，`count(distinct user_name)` | 0 |
| 3 | 问答轮次 `turn_count` | `chat_nodes` | `created_at` | 无 | 0 |
| 4 | 平均每会话轮次 `avg_turns_per_session` | `chat_sessions` + `chat_nodes` | `s.created_at`（仅分母） | `s.archived = 0`、`nullif` | NULL → “—” |
| 5 | 工具链事件数 `tool_chain_events` | `session_events` | `created_at` | `event_type = 'tool_chain'` | 0 |
| 6 | 审批通过率 `approval_rate` | `approval_records` | `created_at` | `nullif(count(*), 0)` | NULL → “—” |
| 7 | Wiki 发布版本数 `published_versions` | `kb_wiki_version` | `published_at` | `status = 'published'` | 0 |
| 8 | 知识空间文档数 `document_count` | `kb_space` + `kb_document` | **无时间窗口** | `s.status = 'active'`、`d.deleted_at is null` | 0（`left join`） |

图说明：周期锚点分为三类——会话侧用 `created_at`（指标 1–5），审批用 `created_at`（指标 6），知识库版本用 `published_at`（指标 7）；指标 8 是**快照口径，不带时间窗口**，复用它的窗口会直接算错。

```mermaid
flowchart TD
    WIN["时间窗口 start_at 与 end_at 左闭右开"] --> S["chat_sessions.created_at"]
    WIN --> N["chat_nodes.created_at"]
    WIN --> E["session_events.created_at"]
    WIN --> A["approval_records.created_at"]
    WIN --> V["kb_wiki_version.published_at"]
    S --> M1["会话数 archived=0"]
    S --> M2["活跃用户数 去重 user_name"]
    S --> M4["平均每会话轮次 仅分母带窗口"]
    N --> M3["问答轮次"]
    E --> M5["工具链事件数 event_type=tool_chain"]
    A --> M6["审批通过率"]
    V --> M7["Wiki 发布版本数 status=published"]
    KB["无时间窗口 快照"] --> M8["知识空间文档数 status=active"]
```

## 一、会话数

统计周期内创建的会话数量。

```sql
select count(*) as session_count
from chat_sessions
where created_at >= :start_at
  and created_at < :end_at
  and archived = 0;
```

口径说明：

- 只统计 `archived = 0` 的活跃会话，**归档会话不计入任何会话类指标**；
- 按 `chat_sessions.created_at` 归属周期，**不是** `updated_at`——因此一个老会话在本周期又有新轮次，不会让本周期会话数增加；
- 同一 `thread_id` 只计一次。`chat_sessions` 一行即一个聊天线程，跨表连接走 `thread_id`，`id` 只是自增主键，不要用它做归属去重。

## 二、活跃用户数

统计周期内有会话记录的去重用户数。

```sql
select count(distinct user_name) as active_users
from chat_sessions
where created_at >= :start_at
  and created_at < :end_at
  and archived = 0;
```

口径说明：

- 以登录账号 `user_name` 去重；`da_sys_user.user_name` 就是主键、没有独立数字用户 ID，所以这里不需要也不应该 join 用户表；
- 不含仅有系统事件、没有会话的用户（`session_events` 里有记录但 `chat_sessions` 无行的用户不计入）；
- **需要「登录活跃」时必须改用 `da_sys_user.login_date`，不要与本指标混用或相加**。`login_date` 是 varchar(20) 且只记最后一次登录，天然没有历史轨迹，两者不可互换。

## 三、问答轮次

统计周期内产生的问答节点数。

```sql
select count(*) as turn_count
from chat_nodes
where created_at >= :start_at
  and created_at < :end_at;
```

口径说明：

- 一行 `chat_nodes` 代表一轮用户提问；`chat_sessions` 上没有任何轮次汇总列，轮次只能由行数得到；
- `node_index` 从 0 开始标轮次，**不代表用户数也不是节点计数**，用它做分母会系统性错位一档；
- 追问、澄清各计一轮；
- 与其他指标不同，本指标**不加 `archived` 过滤**——它统计的是"产生的轮次"，与所在会话后来是否归档无关。

## 四、平均每会话轮次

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

- **分母**是周期内创建的会话数（`count(distinct s.thread_id)`，与指标一同一批会话）；
- **分子**是该批会话关联的**全部** `chat_nodes`，没有时间过滤；
- **已知偏差（必须在报表注明）**：会话跨周期时，分子会包含周期外的轮次，因此本指标**不是**「周期内轮次 ÷ 周期内会话」，与指标三不可互相校验；
- 用 `left join` + `count(n.id)` 使零轮次会话仍留在分母，`nullif(..., 0)` 保证没有任何会话时返回 `NULL`（显示“—”）。

```mermaid
flowchart TD
    W["s.created_at 落在周期内 且 archived=0"] --> DEN["分母: count distinct s.thread_id 周期内创建的会话"]
    W --> J["left join chat_nodes on thread_id"]
    J --> NUM["分子: count n.id 该批会话的全部轮次 不按时间过滤"]
    NUM --> R(["n.id 计数 除以 nullif 分母"])
    DEN --> R
    OUT["周期外轮次被计入分子"] -.-> NUM
```

图说明：窗口只作用在 `chat_sessions` 一侧，落在 `chat_nodes` 一侧没有任何时间约束——这就是跨周期偏差的结构性来源。

## 五、工具链事件数

统计周期内记录到 `tool_chain` 的事件数。

```sql
select count(*) as tool_chain_events
from session_events
where event_type = 'tool_chain'
  and created_at >= :start_at
  and created_at < :end_at;
```

口径说明：

- 该指标是**事件数，不是工具调用次数**——一个 `tool_chain` 事件可能包含多个工具，所以「工具链事件数」天然小于或等于真实调用次数；
- 若要精确统计工具调用，必须**解析 `payload` 的 JSON 字符串**里的工具数组，不能直接 `count(*)`；
- **不要把 `sql` 事件计入工具链**：`session_events.event_type` 的 9 个取值（`user_message/sql/result/analysis/chart/error/plan/clarification/tool_chain`）中，只有 `tool_chain` 属于工具链口径；
- `session_events` 是 append-only 事件表，不存在更新/删除路径，因此本指标可以直接按时段累加，无需去重。

## 六、审批通过率

```sql
select
  sum(case when action = 'approve' then 1 else 0 end)
  / nullif(count(*), 0) as approval_rate
from approval_records
where created_at >= :start_at
  and created_at < :end_at;
```

口径说明：

- 分子是 `approve` 记录数；`approval_records.action` 只有 `approve` / `reject` 两个取值，因此 `case` 的 `else 0` 分支就是拒绝；
- 分母是 `approve + reject` 的合计行数；
- **无审批记录时返回 `NULL`，报表显示“—”**，不要显示 `0%`，也不要为了"好看"把 `nullif` 去掉或套 `coalesce`；
- 本指标按 `created_at`（审批时间）归属周期，不是 `task_id` 创建时间；`approval_records` 与 `kb_audit` 是两类不同日志、没有共享关联键，**不要 join**；
- 注意分母能被"审批人自批"这类违规记录污染：`owner_user` 与 `approver_user` 必须是不同的人属于文档约定的人工约束，表结构并不禁止同值，因此通过率无法单靠 SQL 辨别合规性。

## 七、Wiki 发布版本数

```sql
select count(*) as published_versions
from kb_wiki_version
where status = 'published'
  and published_at >= :start_at
  and published_at < :end_at;
```

口径说明：

- **只统计成功发布版本**（`status = 'published'`）；
- `superseded` 是历史版本，**不重复计入**；`failed` 未成功，不计入；`building` 尚未完成，同样不计入；
- 周期锚点是 `published_at`，**不是 `created_at`**——`kb_wiki_version` 没有 `created_at` 列，用错字段的 SQL 会直接报错；
- 本指标数的是"发布动作的次数（版本行数）"，**不是**"某空间当前几个生效版本"：一个空间可以有多行 `published`，只有一行被 `kb_space.active_version` 指向；回滚只切换指针，不产生新的版本行，因此回滚不会让本指标增加。

## 八、知识空间文档数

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

- **这是唯一不带时间窗口的指标**：它是快照口径，按 `kb_space.slug` 分组输出每个活跃空间的文档数；请不要给它强行套 `[start_at, end_at)`；
- 包含 `wiki` 与 `upload` 两类文档（`kb_document.source_type`），不做 `source_type` 过滤；
- 软删除文档不计入——注意过滤条件写在 **`on` 子句**而不是 `where`，配合 `left join` 才能让零文档的活跃空间仍以 0 出现在结果里；把 `d.deleted_at is null` 挪到 `where` 会把这行空间整条滤掉；
- 只统计 `s.status = 'active'` 的空间，`archived` 空间不出现在结果中；
- **已知膨胀点**：`kb_document` 按版本保留，同一页面会因历史版本出现多行，因此本口径实际上**包含全部版本**。做"当前页数"时必须另加 `d.version = s.active_version or d.version = 'uploads'`（与检索召回使用的版本条件一致）。两个口径的差别是有意的，**不要互相"修正"**。

## 修改口径时的检查清单

1. 时间条件是否仍是左闭右开 `>= :start_at and < :end_at`、字段是否仍是正确的周期锚点（`created_at` / `published_at`）？
2. 「活跃/归档」谓词的编码方向是否与目标表一致（`archived = 0` 还是 `status = 'active'`）？
3. 比率型指标是否仍保留 `nullif(..., 0)`，报表是否仍显示“—”、而不是 0%？
4. 是否引入了新的跨周期偏差（像指标四那样分子不带时间条件）？若有，报表是否已注明？
5. 涉及 `kb_document` 的统计是否需要 `version = active_version or version = 'uploads'` 过滤？
6. 是否同步更新了 `metrics.md` 与 `data-dictionary.md`（口径与字段互为约束，只改一边会静默失真）？

## 相关页面

- [业务数据模型（business_db）](business-data-model.md)：8 个指标依赖的字段、枚举与软删除/append-only 约束。
- [高危 SQL 分级与审批流程](../operations/high-risk-sql-approval.md)：`approval_records` 的写入时机，以及指标六读的那张表的来源。
- [知识库端到端架构与发布入库链路](../architecture/publish-and-ingest-pipeline.md)：`kb_wiki_version.status` 状态迁移与 `kb_space.active_version` 切换，决定指标七与指标八的语义。
- [知识空间、权限与检索隔离](knowledge-spaces-and-acl.md)：`active_version` 与 `uploads` 是检索侧同一条版本约束。
