---
type: operational-runbook
title: 知识库发布、回滚与事故处理 SOP
description: 把 sop.md 中的知识库发布角色分工、七步标准发布流程、回滚步骤（只切换 active_version 而不重新 embedding）、禁止事项与四类发布事故处置整理为可执行操作手册，并用状态图说明 kb_wiki_version 的生命周期。
tags: [operations, runbook, knowledge-base, publish, rollback, incident-response, audit, security, mermaid]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-28T03:07:14.186Z
sources:
  - id: openwiki-source-6d4b4e707b8d60b6ccfa3425
    resource: repo://.github/workflows/openwiki-update.yml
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

# 知识库发布、回滚与事故处理 SOP

本页把 `sop.md`「知识库发布」与「发布事故处理」两节整理成**可照着做**的操作手册：谁有权限做哪一步、发布要走哪七步、回滚到底改了什么、哪些事绝对不许做、出事时按什么顺序排查。版本模型的字段级语义见[业务数据模型（business_db）](../concepts/business-data-model.md)，发布入库链路的整体架构见[知识库端到端架构与发布入库链路](../architecture/publish-and-ingest-pipeline.md)。

> **证据边界（先读）**
> 本仓库只有知识源文档（`sop.md`、`data-dictionary.md`、`metrics.md`、`architecture.md`）、一个 GitHub Actions 工作流与 `openwiki/` 生成物，**不含后端、发布 API、Ingest 服务或管理后台的源码**。因此本页中的 `publish-wiki` 接口、`X-Publish-Token`、`KNOWLEDGE_WIKI_ROOT`、「检索测试」页面 `/admin/knowledge` 等都是**文档已声明的设计契约**，当前检出无法核对实现。可验证的事实只有两处：`kb_wiki_version` / `kb_space` / `kb_audit` / `kb_space_member` 的字段与枚举取值（来自 `data-dictionary.md`），以及 CI 生成侧的 [`.github/workflows/openwiki-update.yml`](../../.github/workflows/openwiki-update.yml) 配置。
> 另需注意：`sop.md` 标准流程第 1 步提到的知识源目录 `knowledge/data-platform/source/` 在当前检出中**并不存在**；实际承载知识源的三个文件是仓库根目录的 `data-dictionary.md`、`metrics.md`、`sop.md`。执行第 1 步时以这三个文件为准。

## 一、角色与职责边界

`sop.md` 的角色表列出三类空间成员角色（`editor` / `publisher` / `owner`，均取自 `kb_space_member.role` 枚举；该枚举还有第四个取值 `viewer`）与平台管理员（`da_sys_user.user_type = '00'`）：

| 角色 | `sop.md` 声明的职责 | 在发布链路上能做的事 | 不能做的事 |
|---|---|---|---|
| `editor` | 修改知识源、提交 PR | 产出候选变更，开 PR | 触发发布、切换 `active_version` |
| `publisher` | 审核生成结果、触发发布、回滚 | 评审 PR、调用 `publish-wiki`、执行回滚 | 管理空间成员、归档空间 |
| `owner` | 管理空间成员、归档空间 | 增删 `kb_space_member`、改 `kb_space.status` | 代替 `publisher` 做内容审核 |
| 平台管理员（`user_type=00`） | 跨空间兜底、处理发布事故 | 无 `kb_space_member` 行也能覆盖各空间，处置事故 | 被 CI 当自动化凭证使用 |

三条必须记住的边界：

- **`editor` ≠ `publisher`。** 提交 PR 与触发发布是两个动作、两个角色。`sop.md` 要求 PR **至少一名 `publisher` 评审**，这是内容进入 `kb_chunks` 之前最关键的人工闸门。
- **`viewer` 不在发布链路上。** 该角色只读检索片段，`sop.md` 的发布角色表里也没有它。
- **平台管理员兜底是"人"的通道，不是"自动化"的通道。** `sop.md` 明确把「不要让 CI 使用管理员账号密码或管理员 JWT」列为禁止事项；管理员身份只用于人工处理事故。角色与权限的完整模型（含 `org` 空间只读、`personal` 仅本人）见[知识空间、权限与检索隔离](../concepts/knowledge-spaces-and-acl.md)。

## 二、标准发布流程（七步）

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart TD
    S1["1 修改知识源<br/>data-dictionary.md / metrics.md / sop.md"] --> S2["2 运行 OpenWiki 更新<br/>本地或 CI，生成 openwiki/"]
    S2 --> S3{"3 PR 评审<br/>至少一名 publisher"}
    S3 -->|"事实无 source 证据<br/>含密钥隐私<br/>SQL 不能在只读库执行"| BACK["打回修改知识源"]
    BACK --> S1
    S3 -->|"通过"| S4["4 合并到主分支"]
    S4 --> S5["5 CI 调用 publish-wiki<br/>携带版本号 + commit SHA"]
    S5 --> S6{"发布结果"}
    S6 -->|"成功"| S7["6 /admin/knowledge 检索测试<br/>至少 3 个问题"]
    S6 -->|"失败"| KEEP["7 保留旧 active_version<br/>修复后重试，不删历史版本"]
    KEEP -->|"重试"| S5
    S7 --> DONE["发布完成"]
```

图说明：评审不通过回到第 1 步而不是绕过评审；发布失败走「保留旧版本 + 重试」分支，永远不删除历史版本行。

逐步的操作要点：

1. **改知识源。** `sop.md` 写的是在 `knowledge/data-platform/source/` 下修数据字典、指标口径或 SOP；本检出中对应文件是 `data-dictionary.md`（表与字段）、`metrics.md`（指标口径与 SQL）、`sop.md`（运维流程）。不要手改 `openwiki/` 下的生成页面——`AGENTS.md` 约定生成物由 CI 重新生成。
2. **本地或 CI 运行 OpenWiki 更新。** CI 侧由 [`.github/workflows/openwiki-update.yml`](../../.github/workflows/openwiki-update.yml) 完成（定时 `0 8 * * *` 或 `workflow_dispatch`，Node 22，`openwiki@0.7.2`），产物以 PR 形式落到 `openwiki/update` 分支。细节与排错见 [OpenWiki 生成与 GitHub Actions 定时更新](../integrations/openwiki-ci-update.md)。**注意：CI 工作流本身没有 `push` 触发**，所以改完知识源不会自动发布，需要手动触发一次更新（或改走第 2 步的"本地运行"）。
3. **PR 评审。** 至少一名 `publisher` 按下表三项逐条核对：

   | 核对项 | 判定标准 |
   |---|---|
   | 事实是否有 `source/` 证据 | 每条结论都能追到知识源文件；无源文档支撑的表述不得进入 wiki |
   | 是否包含密钥、个人隐私、未脱敏数据 | `.env`、API Key、数据库密码、`da_sys_user.password` 的真实值一律不得出现 |
   | 指标 SQL 是否能在只读库执行 | 口径中的 SQL 必须是只读查询，可直接在只读库跑通 |

   第三项与[高危 SQL 分级与审批流程](high-risk-sql-approval.md)互补：被公开的指标 SQL 必须落在低/中风险档，需要走 `approval_required` 审批的写操作与 DDL 不应出现在知识源里。
4. **合并到主分支。** 评审通过后合并；`openwiki/` 的内容由此成为下一次发布的输入。
5. **CI 调用 `publish-wiki`，携带版本号与 commit SHA。** 这两个值正好对应 `kb_wiki_version.version` 与 `kb_wiki_version.commit_sha`——一次 GitOps 发布对应一行版本记录，并被钉到具体 Git 提交。凭证是 `X-Publish-Token`（环境变量 `KNOWLEDGE_PUBLISH_TOKEN`），不是管理员 JWT。
6. **发布后验证。** 在 `/admin/knowledge` 用检索测试验证**至少 3 个问题**。验证时用目标受众的账号复核——平台管理员的跨空间兜底会掩盖 `accessible_space_ids()` 的解析错误，用管理员视角验收会得到偏乐观的结论。
7. **发布失败时保留旧 `active_version`。** 修复后**重试同一版本**，**不要删除历史版本**。`superseded` 版本行是回滚的退路，删掉它就失去了回滚目标。

一次成功发布的顺序不变量：**先建版本行 → 再切片与 embedding → 最后才切 `kb_space.active_version`**。切版本是最后一步，因此中间的失败不会污染线上检索。

## 三、`kb_wiki_version` 状态流转

```mermaid
stateDiagram-v2
    [*] --> building: publish-wiki 携带版本号与 commit SHA
    building --> published: 切片与 embedding 全部成功，回填 document_count 与 chunk_count
    building --> failed: 任一环节报错，旧 active_version 保持不变
    failed --> building: 修复后以同版本重试
    published --> superseded: 更新的版本发布成功，本行退为历史
```

图说明：`kb_wiki_version.status` 只有 `building` / `published` / `failed` / `superseded` 四个取值（来自 `data-dictionary.md`）。回滚**不产生新行、也不重新 embedding**——它只把 `kb_space.active_version` 这个指针重新指向某个已存在的 `published` 行；该历史行的 `status` 是否随之回写，`sop.md` 与 `data-dictionary.md` 均未定义，因此图中不画回边。

四条容易混淆的语义：

1. **回滚不产生新的 `kb_wiki_version` 行。** 它只改 `kb_space.active_version` 这一列的指向。
2. **`failed` 是可重试态。** 修复后以**同一个 `version`** 重试，而不是新开一个版本号，否则「Wiki 发布版本数」与审计记录会被重复计数。
3. **`superseded` 是历史标记，不等于失败。** `metrics.md` 的「Wiki 发布版本数」只统计 `status = 'published'` 且 `published_at` 落在周期内的行，`superseded`（历史）与 `failed`（未成功）都不计入。
4. **`status` 与 `active_version` 不是同一件事。** 一个空间可以有多行 `published` 版本，但只有一个 `active_version` 指向线上生效的那一行；反过来 `active_version` 必须指向一个真实存在的 `published` 行，否则就是**指针悬空**故障，处置方式见第六节「情形四」。

## 四、回滚

**适用场景**（`sop.md`）：新版本内容错误、引用错误、检索质量明显下降。

操作步骤：

1. 打开空间详情 → **版本与发布**；
2. 选择上一个 `published` 版本；
3. 执行回滚，确认 `active_version` 已切换；
4. 用检索测试验证；
5. 把回滚原因记录到审计备注。

```mermaid
sequenceDiagram
    participant P as publisher
    participant Admin as /admin/knowledge
    participant DB as business_db
    participant MV as Milvus kb_chunks
    participant Ret as 检索链路
    P->>Admin: 打开 空间详情 → 版本与发布
    Admin->>DB: 列出 kb_wiki_version 中 status=published 的行
    P->>Admin: 选中上一个 published 版本并执行回滚
    Admin->>DB: 仅更新 kb_space.active_version
    Admin->>DB: 追加 kb_audit 回滚记录与原因
    Note over MV: 不重新 embedding，片段保持原样
    P->>Ret: 用检索测试验证
    Ret->>DB: 读取新的 active_version
    Ret->>MV: 按 active_version 召回该版本已存在的片段
    Ret-->>P: 返回 snippet 与 citation
```

图说明：回滚链路里只有 `kb_space.active_version` 的更新与 `kb_audit` 的追加，**没有任何 embedding 或入库调用**。

**「回滚只切换 `active_version`，不会重新 embedding」是本页最重要的一条约束**，它有三个直接推论：

- **回滚是瞬时且廉价的**，因为它不重跑入库；代价是它**无法修复向量本身的问题**。如果新版本的失败原因是 embedding 模型或维度变了，回滚只是把指针指向一个维度已经不匹配的旧版本——`architecture.md` 明确要求**embedding 模型或维度变化必须重建 `kb_chunks`**，这是唯一需要重跑入库的操作。
- **回滚前必须确认目标版本的 `kb_chunks` 仍然存在**且维度兼容。因为回滚不重建片段，目标版本的片段如果在入库后被清理过，切换后检索会召回空结果或维度报错。
- **回滚不解决"内容本身就不该在"的问题。** 若错误内容是敏感信息（密钥、个人隐私、未脱敏数据），回滚只是让线上不再检索到它，`kb_chunks` 里该版本的片段与 Git 历史中的原文仍然存在，必须另外处置，并在 `kb_audit` 的备注里写清楚。

另外，被回滚掉的版本行**不会被删除或改写**（`sop.md` 禁止事项：「不要手工修改已发布的历史版本」）。它留在表里，状态退为 `superseded`，仍是后续可以再次指向的回滚目标。

## 五、禁止事项与安全边界

`sop.md` 列出四条禁止事项，每条都对应一条具体的风险路径：

| 禁止事项 | 为什么 | 应改为 |
|---|---|---|
| 不要把 `.env`、API Key、数据库密码写入 Wiki | `openwiki/` 的内容会进入 `kb_chunks`，被有权限的用户检索到并可能被引用进回答；写进 Git 也无法真正撤销 | 密钥只放 GitHub Secrets / 环境变量，文档里只写变量名 |
| 不要让 CI 使用管理员账号密码或管理员 JWT | 管理员（`user_type=00`）拥有跨空间兜底权限，把它交给自动化等于把全空间读写权交给流水线 | CI 只持有 `KNOWLEDGE_PUBLISH_TOKEN`，调用时用 `X-Publish-Token` |
| 不要手工修改已发布的历史版本 | 已发布版本与 `commit_sha` 绑定，改它会破坏版本可追溯性与回滚目标 | 改知识源 → 重新发布一个新版本 |
| 不要在同步进行中重复触发发布 | 并发发布会同时写同一个空间的版本与片段，`active_version` 的最终指向不确定 | 等当前同步结束（成功或 `failed`）后再操作 |

三条安全边界（`architecture.md`「安全边界」）：

- **凭证边界**：CI 只持有 `KNOWLEDGE_PUBLISH_TOKEN`，**不持有管理员 JWT**，也没有管理员账号密码。工作流里确实未引用任何管理员凭证——只用 OpenWiki 与 LangSmith 的 secrets。
- **路径边界**：`KNOWLEDGE_WIKI_ROOT` 之外的路径一律拒绝；Wiki 目录对后端只读。也就是说发布/入库只应该读取指定根目录下的 wiki，任何越界路径都应被拒绝。
- **审计边界**：**发布、回滚、成员和文档变更全部写 `kb_audit`**（`actor`、`action`、`target_type`、`target_id`、`detail`、`created_at`）。`kb_audit` 是 append-only 日志，不要在上面设计回填或更新逻辑。

这些边界中，只有「工作流未引用管理员凭证」能在当前检出中直接核对；凭证边界、路径边界与审计写入行为均为文档声明的设计。

## 六、发布事故处理

`sop.md` 的事故处置是四步顺序，第一步永远是**确认 `kb_wiki_version` 最新版本的状态**——状态决定了后面走哪条分支：

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart TD
    A["确认 kb_wiki_version 最新版本状态"] --> B{"最新版本 status 是 failed"}
    B -->|"是"| C["查后端日志与 embedding 返回<br/>修复后以同版本重试"]
    B -->|"否"| D{"active_version 指针有效"}
    D -->|"否 指向的版本不存在"| G["手工切回最近一个 published 版本"]
    D -->|"是"| E{"published 版本内容正确"}
    E -->|"错误"| F["立即回滚到上一版本"]
    E -->|"正确"| OK["无需处置"]
    C --> H["写 kb_audit 并记录交接文档"]
    G --> H
    F --> H
    OK --> H
```

图说明：`failed` 走「排查 + 同版本重试」，指针悬空走「手工切回」，`published` 但内容错误走「立即回滚」；三条处置路径都必须落 `kb_audit` 与交接文档，内容正确时只做记录不做变更。

### 情形一：`status = 'failed'`

- 检查后端日志与 embedding 服务的返回体；
- 修复原因后**重试同一版本**（不要新建版本号）；
- 期间 `active_version` 保持不变，线上继续服务旧版本——这是设计上保证的，不需要额外操作。

### 情形二：`status = 'published'` 但内容错误

- **立即回滚到上一版本**，按第四节回滚流程执行；
- 回滚后核对目标版本的 `kb_chunks` 是否仍在；若错误内容属于敏感信息，还要另行处置片段与 Git 原文。

### 情形三：发布"卡住"或重复触发

- 先确认是否已有正在进行的同步；`sop.md` 禁止在同步进行中重复触发发布，但没有描述具体的锁机制——因此这条约束**只能靠人遵守**，不能指望系统拦截；
- 若怀疑重复触发，以 `kb_wiki_version` 的最新状态 + `kb_audit` 的动作记录判断实际发生了什么，不要靠猜测重发。

### 情形四：`active_version` 指向不存在的版本

- 这是唯一需要**手工改指针**的场景：把 `kb_space.active_version` 切回最近一个 `status = 'published'` 的版本；
- 切换与回滚同性质——**只改指针，不重新 embedding**，因此同样要先确认目标版本的 `kb_chunks` 仍在；
- 排查悬空原因时，交叉查看 `kb_audit`（谁在什么时候做了什么动作）与 `kb_wiki_version`（版本此刻的状态），两者没有共享关联键，需按 `space_id` 与时间线对齐。

### 所有事故的共同收尾

1. 所有操作写入 `kb_audit`（含操作人、动作、对象与 `detail` 详情）；
2. 在**交接文档**中记录事故现象、判定依据、执行的动作与验证结果；
3. 复查发布前的评审环节——事故多半能追到第 3 步的三项核对里被漏掉的那一项。

## 七、发布前后的自查清单

| 时点 | 自查项 |
|---|---|
| 提交 PR 前 | 改的是知识源文件而不是 `openwiki/` 生成页面？ |
| PR 评审 | 三项核对（源证据 / 密钥隐私 / SQL 只读可执行）逐条签字？评审人是 `publisher`？ |
| 触发发布前 | 上一次同步已结束？带上版本号与 commit SHA？凭证是 `KNOWLEDGE_PUBLISH_TOKEN` 而非管理员 JWT？ |
| 发布后 | `/admin/knowledge` 检索测试至少 3 个问题，且用目标受众账号？ |
| 发布失败 | 保留旧 `active_version`？修复后重试同版本？没有删除历史版本行？ |
| 回滚时 | 目标版本 `status = 'published'` 且其 `kb_chunks` 仍存在？只在切指针？原因写进 `kb_audit` 备注？ |
| 事故收尾 | `active_version` 指向的版本真实存在？`kb_audit` 有记录？交接文档已更新？ |

## 八、变更本页涉及的知识源时的同步义务

- 修改 `sop.md` 的「标准流程」步骤、「回滚」步骤或「禁止事项」时，同步检查本页的流程图、自查清单与禁止事项表——图是从步骤推导出来的，步骤改了图不改就会失真。
- 修改 `kb_wiki_version.status` 枚举或 `kb_space.active_version` 的语义时，属于破坏性变更：必须同步检查 `metrics.md` 的「Wiki 发布版本数」过滤条件、本页的状态图，以及[发布入库链路](../architecture/publish-and-ingest-pipeline.md)中的版本不变量。
- 修改 `kb_audit` 字段语义时，同步检查本页「所有事故的共同收尾」与成员/文档变更的留痕要求。
- 本页是**生成物**：编辑对象是 `sop.md` / `architecture.md` / `data-dictionary.md`，改完后由 CI 里的 OpenWiki 重新生成，不要手工修改 `openwiki/` 下的页面。

## 相关页面

- [知识库端到端架构与发布入库链路](../architecture/publish-and-ingest-pipeline.md)：发布 API、Python Wiki Ingest、版本模型与安全边界的整体视图。
- [OpenWiki 生成与 GitHub Actions 定时更新](../integrations/openwiki-ci-update.md)：标准流程第 2 步的生成侧细节——触发方式、`continue-on-error` 与部分进度 PR 的语义、`fetch-depth: 0` 的必要性。
- [高危 SQL 分级与审批流程](high-risk-sql-approval.md)：SQL 风险四级分级、`approval_required` 审批回路与 `approval_records`；对应 PR 评审第三项「指标 SQL 是否能在只读库执行」的上下游。
- [业务数据模型（business_db）](../concepts/business-data-model.md)：`kb_wiki_version` / `kb_space` / `kb_audit` / `kb_space_member` 的字段语义与易混淆点。
- [知识空间、权限与检索隔离](../concepts/knowledge-spaces-and-acl.md)：角色模型、`user_type=00` 兜底与检索隔离不变量。
