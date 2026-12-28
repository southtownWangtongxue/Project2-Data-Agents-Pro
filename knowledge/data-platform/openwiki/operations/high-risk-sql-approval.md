---
type: operational-policy
title: 高危 SQL 分级与审批流程
description: 定义 SQL 的四级风险分类（允许 / 记录审计 / 必须审批 / 直接拒绝）、Agent 发出 approval_required 后的审批与终止分支、approval_records 的记录字段，以及"审批人不得自批"这一人工约束及其可审计性边界。
tags: [operations, sql, risk-grading, approval, audit, approval-records, human-in-the-loop, mermaid]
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

# 高危 SQL 分级与审批流程

本页把 `sop.md` 中「SQL 审批」一节整理为可直接执行的分级规则与审批流程，并与 `metrics.md` 的「审批通过率」指标、`data-dictionary.md` 的 `approval_records` 表对齐。知识库发布与回滚侧的运维流程见[知识库发布、回滚与事故处理 SOP](release-rollback-sop.md)，字段级语义见[业务数据模型（business_db）](../concepts/business-data-model.md)。

> **证据边界**
> 本仓库只有知识源文档（`sop.md`、`data-dictionary.md`、`metrics.md`）、`architecture.md` 与一个 CI 工作流，**不含任何 Agent 后端源码**。因此下文的「Agent 识别高危 SQL」「发出 `approval_required`」「`approve` 后继续执行」都是**文档已声明的设计契约**，当前检出中无法核对实现位置、分级器（分类器）规则或 `approval_required` 的载荷格式；本页凡涉及"保证/不变量"的表述，都应理解为文档约定，而非代码强制执行的约束。同理，本仓库也没有任何核查"审批人不得自批"的校验代码可作证据。

## 一、SQL 风险分级

`sop.md` 把 SQL 按影响面分为四级，**处理动作随级别递增**，从"无感放行"到"直接拒绝"：

| 级别 | 典型示例（`sop.md` 原文） | 处理动作 |
|---|---|---|
| 低 | `SELECT` 单表、带 `LIMIT` | 允许 |
| 中 | 多表 JOIN、聚合、跨 schema 只读 | 允许，**记录审计** |
| 高 | `UPDATE` / `DELETE` / `INSERT`、DDL、无 `WHERE` 的更新 | **必须审批** |
| 禁止 | 删库、提权、读取系统凭据 | **直接拒绝** |

级差的三条要点：

1. **"允许"不等于"无痕"**。中风险与低风险同属"允许执行"，差别就在是否写入审计——写只读报表 SQL 时不要把"能跑通"当成"不用留痕"。
2. **分级依据是语句形态，不是业务语气**。`UPDATE` / `DELETE` / `INSERT` 与 DDL 无论改多少行都归为高风险；反过来，"没有 `WHERE` 的更新"被单独列为高风险示例，说明**缺失过滤条件本身就是升级信号**，不是等数据被改坏了才算高危。
3. **"禁止"档不进入审批**。删库、提权、读取系统凭据属于直接拒绝，不走人工审批，因此**在 `approval_records` 里不会留下记录**——这意味着仅凭审批记录无法证明一条被拒的语句曾经被拦下。

风险分级的判定与后续处理分支：

```mermaid
flowchart TD
    Q["收到待执行 SQL"] --> CLS{"风险分级"}
    CLS -->|"低: SELECT 单表带 LIMIT"| OK["允许执行"]
    CLS -->|"中: JOIN 聚合 跨 schema 只读"| AUD["允许执行并记录审计"]
    CLS -->|"高: UPDATE DELETE INSERT DDL 无 WHERE 更新"| AR["发出 approval_required"]
    CLS -->|"禁止: 删库 提权 读系统凭据"| DENY["直接拒绝"]
    AR --> CHK{"审批人核对 SQL 与目标表与影响行数"}
    CHK -->|"approve"| GO["继续执行"]
    CHK -->|"reject"| STOP["记录原因并终止"]
    GO --> REC["写入 approval_records"]
    STOP --> REC
```

图说明：四级风险产生四条互斥分支——只有「高」会进入 `approval_required` 审批回路并落 `approval_records`；「禁止」档在建单前就被拒绝，「中」档只增加审计而不增加等待。

### 执行侧的只读前提

`sop.md` 在「知识库发布」的标准流程里要求 PR 评审时确认「指标 SQL 是否能在只读库执行」。这是一条**更靠前**的约束：知识源里被公开的指标 SQL 必须能在只读库跑通，因此[指标口径与统计 SQL](../concepts/metric-definitions.md)中那 8 个指标 SQL 全部是只读聚合查询、不含任何写入，天然落在低/中风险档，不需要审批。真正需要走审批的是**面向业务库的即席写操作与 DDL**，而不是这些看板 SQL。

## 二、审批流程：从 `approval_required` 到落库

`sop.md` 的五步流程如下，每一步都对应一个可核查的事实：

1. **Agent 识别高危 SQL，发出 `approval_required`**——这是流程的触发点。`approval_required` 是文档声明的审批请求信号，它同时是 `approval_records.task_id` 里的"任务标识"来源（见[数据模型](../concepts/business-data-model.md)中对 `task_id` 的说明：`task_id` 不是自增 `id`）。
2. **审批人核对 SQL、目标表、影响行数**——核对项是三件：语句本身、作用对象（表）、以及影响范围（行数）。**影响行数是审批判断的核心输入**，因此审批前应能给出预估行数，而不是等执行后回填。
3. **`approve` 后继续执行；`reject` 记录原因并终止**——两个分支都是终态分支，没有"带条件通过"或"稍后重提"的文档定义。`reject` 一侧**必须记录原因**（即 `comment` 不能为空）。
4. **审批结果写入 `approval_records`，包含 `task_id`、审批人和意见**——记录是流程的强制产物，不是可选日志。
5. **审批人不得批准自己的高危操作**——跨字段的硬约束，详见下文。

### 审批状态与分支

```mermaid
stateDiagram-v2
    state "待分级 SQL" as Pending
    state "已发出 approval_required" as Requested
    state "已审批 via approve" as Approved
    state "已审批 via reject" as Rejected
    state "执行完成" as Executed
    state "已终止" as Terminated
    state "直接拒绝" as Forbidden
    state "允许放行 仅低中风险" as Allowed
    [*] --> Pending
    Pending --> Allowed : 低或中风险 中风险另记审计
    Pending --> Forbidden : 禁止档 删库提权读凭据
    Pending --> Requested : 高风险 无 WHERE 更新 DDL
    Requested --> Approved : 审批人 approve
    Requested --> Rejected : 审批人 reject 并记录原因
    Approved --> Executed : 继续执行并写入 approval_records
    Rejected --> Terminated : 写入 approval_records 后终止
    Allowed --> [*]
    Forbidden --> [*]
    Executed --> [*]
    Terminated --> [*]
```

图说明：`Requested` 是唯一的等待态，它只能流向 `Approved` 或 `Rejected` 两个终态；只有后两条路径会写 `approval_records`，`Forbidden` 与 `Allowed` 都不经过审批表。

## 三、`approval_records` 记录的语义与边界

审批结果落到 `approval_records`（高危操作审批记录）。该表在 `approval_records` 一行代表**一次审批结论**，字段语义如下（完整字段定义见[业务数据模型](../concepts/business-data-model.md)）：

| 字段 | 在审批流程里的角色 |
|---|---|
| `task_id` | 审批任务 ID，对应 Agent 发出 `approval_required` 的任务标识，**不是自增 `id`** |
| `owner_user` | 任务所有者，即被审批操作的责任人 |
| `approver_user` | **实际审批人**，与 `owner_user` 必须是不同的人 |
| `action` | 审批结论，枚举仅 `approve` / `reject` 两值 |
| `comment` | 审批意见；`reject` 时必须记录原因 |
| `created_at` | 审批时间，也是「审批通过率」的周期归属锚点 |

用这张表排障或对账时，有四条容易出错的边界：

- **一行 = 一次审批结论，不是一次 SQL**。表里没有任何 SQL 文本、目标表名或影响行数字段——审批结论与 SQL 语句本身之间的关联只能靠外部的任务/会话记录回溯，不能指望从 `approval_records` 反查语句。需要"谁在什么时候被审了哪条 SQL"时，必须另查会话侧的事件流（`session_events` 的 `sql` / `tool_chain` 事件）。
- **`reject` 与"被禁止"不是一回事**。`action = 'reject'` 表示高风险 SQL 进入过审批并被否决；「禁止」档在建单前就被拒绝，**不会留下 `reject` 行**。因此审批通过率高不等于风险控制好——被拦得最多的可能是最高危的那一类。
- **`approval_records` 与 `kb_audit` 是两类日志，不要 join**。前者记录单次高危操作的审批结论；后者记录知识库侧的发布/回滚/成员/文档变更动作，两者没有共享关联键。
- **周期锚点是 `created_at`（审批时间）**，不是任务创建时间。同一任务跨周审批时，它出现在审批发生的那一周。

### 与「审批通过率」指标的接口

`metrics.md` 的「审批通过率」直接读这张表，本页的写入语义直接决定该指标的分母：

```sql
select
  sum(case when action = 'approve' then 1 else 0 end)
  / nullif(count(*), 0) as approval_rate
from approval_records
where created_at >= :start_at
  and created_at < :end_at;
```

- 分子是 `approve` 行数，分母是 `approve + reject` 的合计行数；`action` 只有两个取值，所以 `else 0` 就是拒绝；
- **无审批记录时返回 `NULL`，报表显示“—”而不是 `0%`**；不要去掉 `nullif` 或套 `coalesce(..., 0)`；
- **这个指标无法辨别审批是否合规**。`owner_user` 与 `approver_user` 同值（自批）在表结构上完全合法，SQL 也照样把它计入分子——通过率是"流程吞吐"指标，不是"合规率"指标。指标细节见[指标口径与统计 SQL](../concepts/metric-definitions.md)。

## 四、"审批人不得自批"约束及其可审计性

`sop.md` 第 5 条要求**审批人不得批准自己的高危操作**。这条约束的性质需要说清楚，否则很容易被误当成有系统兜底：

- **它是人工/流程约束，不是数据库约束**。`approval_records` 同时存 `owner_user` 与 `approver_user`，但表结构**不禁止两列同值**，也不存在（在本仓库可核对范围内的）校验逻辑。也就是说，系统能否拦住自批取决于 Agent/审批入口的实现，而该实现不在当前检出中。
- **合规性只能事后查表**。既然表里同时留了两个字段，事后审计的判定条件就是 `approver_user = owner_user`——这是唯一可用的检查方式。写审计查询时把它当作**违规标记**，而不是正常情况。
- **自批记录会污染指标**。「审批通过率」的分母包含全部 `approve + reject` 行，自批的 `approve` 行同样计入分子，因此不能从这个比率反推审批质量；发现 `approver_user = owner_user` 时应在报表口径上单独剔除或加注解（是否剔除属报表约定，本仓库文档未规定，需与看板口径负责人确认后再改 SQL）。
- **派单时应显式排除所有者**。既然系统不强制，流程上的兜底动作是：审批请求不得路由回 `owner_user` 自己；`owner_user` 收到自己的待审批任务时应转派他人而不是自行处理。

## 五、常见误操作与自查清单

1. **把「允许」理解成「不用留痕」**——中风险（多表 JOIN、聚合、跨 schema 只读）是"允许 + 记录审计",别漏掉审计。
2. **`DELETE` 带了 `WHERE` 就以为降级**——`UPDATE/DELETE/INSERT` 整体属于高风险档；"无 `WHERE` 更新"只是被额外点名的加重情形，不是唯一触发条件。
3. **把「禁止」档送进审批**——删库、提权、读取系统凭据应直接拒绝，走审批等于给了它被批准的机会。
4. **`reject` 不写原因**——`comment` 是流程要求的一部分；缺原因的拒绝记录无法回答"为什么没让执行"。
5. **用 `approval_records.id` 当审批任务号**——对外沟通应使用 `task_id`；自增 `id` 只是表内主键。
6. **把 `approval_records` 与 `kb_audit` 关联起来查**——两类日志无共享关联键，join 出来的结果没有意义。
7. **修改 `action` 枚举**——`approve` / `reject` 只有两个值，新增取值会让「审批通过率」的 `case ... else 0` 把新取值静默算进分母的"拒绝"侧。改枚举必须同步检查 `metrics.md` 的分子/分母定义。

## 六、变更本页涉及的知识源时的同步义务

- 修改 `sop.md` 的「风险分级」表或「审批流程」步骤时，同步检查本页的分级表、流程图与 `approval_records` 字段说明；流程图里的分支是从那张表推导出来的，表改了图不改就会失真。
- 修改 `approval_records` 的字段语义（尤其是 `action` 枚举或 `task_id` 的含义）时，必须同步检查 `metrics.md` 中的「审批通过率」——口径失真不会报错，只会静默偏掉。
- 本页是**生成物**：编辑对象是 `sop.md` / `data-dictionary.md` / `metrics.md`，改完后由 CI 里的 OpenWiki 重新生成，不要手工修改 `openwiki/` 下的页面。

## 相关页面

- [业务数据模型（business_db）](../concepts/business-data-model.md)：`approval_records` 的字段语义、与 `kb_audit` 的区分，以及 `owner_user` / `approver_user` 的约束性质。
- [指标口径与统计 SQL](../concepts/metric-definitions.md)：指标六「审批通过率」的 SQL、周期锚点与 `NULL` 显示约定。
- [知识库发布、回滚与事故处理 SOP](release-rollback-sop.md)：另一条运维主线——发布角色、回滚步骤、事故处理与禁止事项。
- [知识库端到端架构与发布入库链路](../architecture/publish-and-ingest-pipeline.md)：整体组件与安全边界，含「全部变更写 `kb_audit`」这一相邻的审计约定。
