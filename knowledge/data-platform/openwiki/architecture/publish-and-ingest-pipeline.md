---
type: architecture-overview
title: 知识库端到端架构与发布入库链路
description: 综述知识源经 OpenWiki CI 生成、经发布 API 与 Python Wiki Ingest 写入 Milvus kb_chunks、最终由检索链路引用回答的整体组件与数据流，并说明 kb_wiki_version/kb_space.active_version 版本模型、安全边界，以及仓库内可验证事实与文档声明的界限。
tags: [architecture, pipeline, knowledge-base, publish, ingest, versioning, security, mermaid]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-28T03:07:14.186Z
sources:
  - id: openwiki-source-6d4b4e707b8d60b6ccfa3425
    resource: repo://.github/workflows/openwiki-update.yml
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

# 知识库端到端架构与发布入库链路

本页说明 DataAgent Pro 知识库从**知识源**到**检索回答**的完整链路：谁负责生成、谁负责发布、谁负责切片入库、版本如何切换、权限在哪里拦截。

> **证据边界（务必先读）**
> 本仓库只是一套**知识库文档源 + 一个 GitHub Actions 工作流**，不包含后端、发布 API、Ingest 服务或检索服务的源码（全仓无 `.py` 文件，除 `.github/workflows/openwiki-update.yml` 外无其他工作流）。因此下文严格区分两类命题：
> - **可验证事实**：能在仓库文件中直接核对的（CI 工作流配置、文档声明）。
> - **文档已声明的设计**：仅由 `architecture.md` / `sop.md` / `data-dictionary.md` 描述，**当前检出无法验证其实现**，引用时按"设计约定"理解。
>
> 另需注意：文档中反复出现的 `knowledge/data-platform/source/` 目录在本检出中并不存在；当前仓库实际承载知识源的三个文件是 `data-dictionary.md`、`metrics.md`、`sop.md`。

## 组件与数据流总览

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart TD
    SRC["知识源 knowledge/data-platform/source/"] --> CI["OpenWiki CI 工作流<br/>ubuntu-latest + Node 22"]
    CI --> WIKI["openwiki/**.md + .claims/"]
    WIKI --> PR["create-pull-request<br/>分支 openwiki/update"]
    PR --> PUB["发布 API<br/>X-Publish-Token"]
    PUB --> ING["Python Wiki Ingest"]
    ING --> VER["kb_wiki_version<br/>status=building -> published"]
    VER --> ACT["kb_space.active_version 切换"]
    ING --> CHUNK["Milvus kb_chunks"]
    ACT --> RET["检索链路<br/>KnowledgePrincipal"]
    CHUNK --> RET
    RET --> ANS["引用回答 wiki:page#section 或 doc:file#chunk"]
```

图说明：流水线分为**生成侧**（OpenWiki 在 CI 中产出 wiki 与 claims）、**发布侧**（发布 API 凭 token 触发 Ingest）和**消费侧**（检索只读 `active_version` 对应的 `kb_chunks`）三段；生成侧的一切改动都必须以 PR 形式落地。

### 各段职责

| 段 | 责任方 | 关键产物 | 文档中声明的契约 |
|---|---|---|---|
| 生成 | OpenWiki CI（Node 22，`openwiki@0.7.2`） | `openwiki/*.md`、`.claims/` | 定时/手动刷新，结果经 PR 提交 |
| 发布 | 发布 API | `kb_wiki_version` 记录 | 需要 `X-Publish-Token`，不接受管理员 JWT |
| 入库 | Python Wiki Ingest | Milvus `kb_chunks` | 按版本切片并 embedding |
| 消费 | 检索工具 / 主 Agent | `snippet/score/citation` | 先解析 `accessible_space_ids()` 再召回 |

## 阶段一：知识源与 OpenWiki 生成

**可验证事实。** 仓库根目录的知识源文档即 `data-dictionary.md`、`metrics.md`、`sop.md`，它们同时是 OpenWiki 本次生成任务的 seed 来源。CI 工作流 `OpenWiki Update` 的触发源只有两个：`workflow_dispatch` 与 `schedule` 的 `0 8 * * *`（每 8 时 UTC 一次），**没有 `push` 触发**——生成不随知识源改动实时发生，而是日批刷新或人工触发。

工作流的关键约束（均可在 `.github/workflows/openwiki-update.yml` 逐行核对）：

- 权限为 `contents: write` + `pull-requests: write`，因此产物**走 PR 而非直推主分支**。
- `actions/checkout` 使用 `fetch-depth: 0`，注释明确说明浅克隆会让 `openwiki code --update` 无法对上次文档化的 commit 做 diff，更新会跑在空变更摘要上。
- `node-version: "22"`，全局安装 `openwiki@0.7.2`、`mermaid@11.16.0`、`jsdom@29.1.1`（后两者用于 Mermaid 图的高保真校验）。
- 运行 `openwiki code --update --print`，provider 为 `openai-compatible`，模型 `deepseek-chat`；密钥与地址来自仓库 secrets/vars：`OPENAI_COMPATIBLE_API_KEY`、`OPENAI_COMPATIBLE_BASE_URL`、`OPENWIKI_LANGSMITH_API_KEY`、`LANGSMITH_API_KEY`。
- 该步骤是 `continue-on-error: true`：即使 OpenWiki 运行失败，后续步骤仍以 `!cancelled()` 为条件执行，因此**失败时会保留已完成页面的部分产物并照样开 PR**；`peter-evans/create-pull-request` 的 body 明确写明，`failure` 场景下该 PR 只保留失败前完成的页面，合并后作为下次日批的基线。
- 运行态文件 `openwiki/.run.json` 在打包前被 `rm -f` 删除，不进入提交；提交路径限定为 `openwiki,AGENTS.md,.github/workflows/openwiki-update.yml`，`CLAUDE.md` 仅在存在时加入（缺失会导致 `git add` 失败并暂存空内容）。
- 最后一步 `Propagate OpenWiki failure` 在 `steps.openwiki.outcome == 'failure'` 时 `exit 1`，把被 `continue-on-error` 吞掉的失败重新暴露给工作流状态。

**设计契约。** `AGENTS.md` 约定生成物 `openwiki/` 不应手工编辑，应改源文档后由 OpenWiki 重新生成；检索工具不可用时才按 `openwiki/quickstart.md` 的链接走读。

## 阶段二：发布 API 与 Python Wiki Ingest

```mermaid
sequenceDiagram
    participant CI as OpenWiki CI
    participant Pub as 发布 API
    participant Ing as Python Wiki Ingest
    participant DB as business_db
    participant MV as Milvus kb_chunks
    CI->>Pub: publish-wiki（版本号 + commit SHA，X-Publish-Token）
    Pub->>DB: 插入 kb_wiki_version，status=building
    Pub->>Ing: 触发切片与 embedding
    Ing->>MV: 写入该版本的片段
    alt 全部成功
        Ing->>DB: status=published，写 document_count 与 chunk_count
        Pub->>DB: 更新 kb_space.active_version
    else 任一环节失败
        Ing->>DB: status=failed
        Note over DB: active_version 保持不变，继续服务旧版本
    end
    Pub->>DB: 追加 kb_audit 记录
```

图说明：发布是"先建版本行 → 再入库 → 最后切 `active_version`"的顺序，切版本是最后一步，因此失败不会污染线上检索。

**文档已声明的设计**（`architecture.md`、`sop.md`）：

- 发布入口被称作 `publish-wiki`，调用时携带**版本号与 commit SHA**；`kb_wiki_version` 中对应的字段正是 `version` 与 `commit_sha`。
- 凭证是 `X-Publish-Token`（文档环境变量为 `KNOWLEDGE_PUBLISH_TOKEN`），**CI 不持有管理员账号密码或管理员 JWT**；「不要让 CI 使用管理员账号密码或管理员 JWT」被列入禁止事项。
- 入库侧把 wiki 页面切片写入 Milvus 集合 `kb_chunks`，并把页数/片段数回填到 `kb_wiki_version.document_count` / `chunk_count`。
- 发布被禁止并发重复触发（「不要在同步进行中重复触发发布」），但没有描述具体的锁机制。
- 发布/回滚/成员/文档变更**全部写 `kb_audit`**（`action`、`actor`、`target_type`、`target_id`、`detail`）。

**可验证的字段契约。** `kb_wiki_version` 的 `status` 取值集合为 `building/published/failed/superseded`，`kb_document` 以 `version` 字段（Wiki 版本号或字面量 `uploads`）区分文档归属；`kb_document.source_type` 区分 `wiki` 与 `upload`，说明检索库同时容纳 Wiki 发布内容与用户上传文档。由于 `kb_document` 按版本保留，同一页面的历史版本会产生多行——`metrics.md` 的"知识空间文档数"口径明确要求统计当前页数时附加 `version = active_version OR version = 'uploads'`。

## 阶段三：版本模型与状态迁移

```mermaid
stateDiagram-v2
    [*] --> building: 发布 API 收到 publish-wiki
    building --> published: 切片与 embedding 全部成功
    building --> failed: 任一环节报错，保留旧 active_version
    published --> superseded: 新版本发布成功或被回滚替换
    failed --> [*]: 修复后以同版本重试
    superseded --> published: 回滚把 active_version 切回该版本
```

图说明：`kb_wiki_version.status` 的四个取值构成版本生命周期；回滚只是一次 `active_version` 的重新指向，不产生新版本行，也不重新 embedding。

不变量与操作约束：

1. **一次 GitOps 发布产生且仅产生一个 `kb_wiki_version` 行**，`commit_sha` 把版本钉到具体 Git 提交上。
2. **只有发布成功才更新 `kb_space.active_version`**；失败保留旧版本，线上检索不受影响。
3. **回滚只切换 `active_version`**，不重新 embedding——因此回滚前必须确认目标版本的 `kb_chunks` 仍然存在且维度兼容。
4. **embedding 模型或维度变化必须重建 `kb_chunks`**；这是唯一需要重跑入库的操作，回滚不覆盖它。
5. `superseded` 是历史版本标记：`metrics.md` 的"Wiki 发布版本数"只统计 `status = 'published'` 且按 `published_at` 落在周期内的行，明确排除 `superseded`（避免重复计数）与 `failed`（未成功）。
6. 事故处置（`sop.md`）：`failed` 查后端日志与 embedding 返回后**以同版本重试**；`published` 但内容错误立即回滚；`active_version` 指向不存在版本时手工切回最近一个 `published`；所有操作写 `kb_audit` 并记录交接。

回滚的操作细节与角色分工见[发布、回滚与事故处理 SOP](../operations/release-rollback-sop.md)；版本相关表的字段级语义见[业务数据模型](../concepts/business-data-model.md)。

## 阶段四：检索链路与引用

**文档已声明的设计**（`architecture.md`「检索链路」）：

1. `search_knowledge` / `retrieve_knowledge` 先读取 `KnowledgePrincipal`；
2. 用 `accessible_space_ids()` 查询该主体的 personal + team + org 空间集合；
3. 对每个空间**按 `active_version` 与 `uploads`** 查询 Milvus——即只召回"当前生效版本"与用户上传文档，历史 `superseded` 版本不会被召回；
4. 合并、去重、按分数排序；
5. 返回 `snippet/score/citation`；
6. 主 Agent 只基于片段回答，并标注 `[wiki:page#section]` 或 `[doc:file#chunk]`。

关键不变量：**先解析用户可访问的 `space_id`，再召回，绝不先召回后过滤**。这条约束把权限判定前移到查询条件里，避免跨空间内容出现在候选集中。空间类型与角色模型（`personal` 仅本人、`team` 按 `viewer/editor/publisher/owner`、`org` 所有登录用户只读、`user_type=00` 平台管理员跨空间兜底）详见[知识空间、权限与检索隔离](../concepts/knowledge-spaces-and-acl.md)。

`kb_space.slug` 是空间与 Wiki 目录之间的绑定键（「唯一短标识，对应 Wiki 目录名」），因此入库时按 slug 定位目录，检索时按 `space_id` 过滤，两者通过 `kb_space` 行关联。

## 安全边界

| 边界 | 声明的约束 | 实现状态 |
|---|---|---|
| CI 凭证 | CI 只持有 `KNOWLEDGE_PUBLISH_TOKEN`，不持有管理员 JWT 或管理员密码 | 仅文档声明；工作流中确实未引用任何管理员凭证，只用 OpenWiki 与 LangSmith 的 secrets |
| 路径限制 | `KNOWLEDGE_WIKI_ROOT` 之外的路径一律拒绝 | 仅文档声明 |
| 只读目录 | Wiki 目录对后端只读 | 仅文档声明 |
| 审计 | 发布、回滚、成员、文档变更全部写 `kb_audit` | 仅文档声明（表结构可验证，写入行为不可验证） |
| 生成物变更 | 生成物只能通过 PR 进入主分支，需至少一名 `publisher` 评审 | 评审要求为文档声明；PR 形式为可验证事实 |

评审时 `publisher` 需要核对三点（`sop.md`）：事实是否有源文档证据、是否包含密钥/个人隐私/未脱敏数据、指标 SQL 是否能在只读库执行。这三点与「不要把 `.env`、API Key、数据库密码写入 Wiki」的禁止事项互为补充——因为 `openwiki/` 的内容最终会进入 `kb_chunks`，被平台内所有有权限的用户检索到，所以内容审查是这条链路最关键的人工闸门。

## 修改这条链路时的注意事项

- **改 CI 工作流** → 注意 `continue-on-error` 与失败传播的配对关系：去掉传播步骤会让失败静默；去掉 `continue-on-error` 则失败时不再产出"部分进度 PR"。同时 `fetch-depth: 0` 不可退化为浅克隆。细节见 [OpenWiki 生成与 GitHub Actions 定时更新](../integrations/openwiki-ci-update.md)。
- **改知识源** → 编辑 `data-dictionary.md` / `metrics.md` / `sop.md`，不要手改 `openwiki/` 下生成页面；若新增字段或枚举，需与 `kb_wiki_version.status`、`kb_document.version` 等版本相关取值保持一致，否则版本统计口径会静默失真。
- **改 embedding 配置** → 视为破坏性变更，必须重建 `kb_chunks` 并同步更新回填的 `chunk_count`；回滚无法补救维度不匹配。
- **改权限模型** → `accessible_space_ids()` 的"先解析后召回"不变量不能被改成后置过滤，否则跨空间数据泄漏。

## 相关页面

- [业务数据模型（business_db）](../concepts/business-data-model.md)：`kb_space` / `kb_wiki_version` / `kb_document` / `kb_audit` 字段级定义。
- [知识空间、权限与检索隔离](../concepts/knowledge-spaces-and-acl.md)：空间类型、角色、`KnowledgePrincipal` 与引用格式。
- [OpenWiki 生成与 GitHub Actions 定时更新](../integrations/openwiki-ci-update.md)：生成侧工作流逐步骤说明。
- [知识库发布、回滚与事故处理 SOP](../operations/release-rollback-sop.md)：发布/回滚的可执行步骤。
- [Quickstart：本仓库导航](../quickstart.md)：仓库结构与任务路由。
