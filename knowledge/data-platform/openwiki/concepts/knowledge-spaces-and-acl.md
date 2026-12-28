---
type: access-control-concept
title: 知识空间、权限与检索隔离
description: 说明 personal/team/org 三类知识空间、viewer/editor/publisher/owner 四类角色、平台管理员(user_type=00)兜底的权限模型，以及检索前先由 accessible_space_ids() 解析可访问空间、再由 KnowledgePrincipal 过滤的隔离不变量与片段引用格式。
tags: [knowledge-base, acl, multi-tenancy, retrieval-isolation, rbac, mermaid]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-28T03:07:14.186Z
sources:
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

# 知识空间、权限与检索隔离

本页回答三个问题：**谁能看到哪些知识**（空间类型 + 角色 + 平台管理员兜底）、**"只能看到"如何落实到检索**（先解析 `space_id` 再召回），以及**回答里引用的片段怎么标注**。

> **证据边界（务必先读）**
> 本仓库只有知识源文档（`architecture.md`、`data-dictionary.md`、`metrics.md`、`sop.md`）、一个 GitHub Actions 工作流和 `openwiki/` 生成物，**不含任何后端、检索服务或发布 API 源码**。因此本页的权限矩阵、`accessible_space_ids()`、`KnowledgePrincipal` 等均为**文档已声明的设计**，无法在当前检出中核对实现；凡"保证/不变量"都应理解为文档契约。可验证的只有字段名与枚举取值（来自 `data-dictionary.md`）与操作流程（来自 `sop.md`）。

## 一、空间模型：三类空间与 `kb_space`

空间是权限的最小边界，也是检索的第一道分区键。`kb_space` 用 `type` 字段承载三类空间，用 `status` 区分 `active` / `archived`。

| 空间类型 (`kb_space.type`) | 谁能检索 | 谁能写入/治理 | 归属字段 |
|---|---|---|---|
| `personal` | 仅本人（`owner_user` 本人） | 本人 | `kb_space.owner_user` |
| `team` | 通过 `kb_space_member` 授予角色的成员 | 按 `kb_space_member.role` 分档 | `owner_user` + 成员表 |
| `org` | **所有登录用户只读** | 不落在普通成员维度上（见下） | `owner_user` |

要点与易踩的坑：

- **`personal` 空间"每个用户自动创建"**（`architecture.md`）。它是按用户隔离的默认落点，也是"用户自己的上传文档"能被别人看到的唯一屏障——`personal` 空间只有本人可检索，不需要 `kb_space_member` 行。
- **`org` 是全体登录用户只读**，不是"所有空间都默认共享"。`viewer/editor/publisher/owner` 这套角色描述的是 `team` 空间的访问档位；`org` 的读权限来自"已登录"这一事实本身。
- **`kb_space.slug` 是空间与 Wiki 目录的绑定键**（"唯一短标识，对应 Wiki 目录名"）：入库侧按 `slug` 定位目录，检索侧按 `space_id` 过滤，两者经 `kb_space` 一行关联。因此**改 `slug` 会断掉目录映射**，属于破坏性变更。
- `kb_space.status = 'archived'` 是**归档而非删除**：归档空间不参与"知识空间文档数"统计（该口径要求 `s.status = 'active'`），但在权限模型里它是"仍存在的空间"，检索是否会命中取决于 `active_version` / 文档状态，不要把它当作已删除。

```mermaid
flowchart TD
    U["登录用户 da_sys_user"] --> Q{"user_type = 00?"}
    Q -->|"是：平台管理员兜底"| ALL["跨空间可访问集合"]
    Q -->|"否：普通用户"| SELF["personal: 本人 owner_user 的空间"]
    Q -->|"否：普通用户"| MEM["team: kb_space_member 中 role 命中的空间"]
    Q -->|"否：普通用户"| ORG["org: 所有 type=org 的空间只读"]
    ALL --> IDS["accessible_space_ids()"]
    SELF --> IDS
    MEM --> IDS
    ORG --> IDS
```

图说明：三类空间是 `accessible_space_ids()` 的三个固定来源（personal + team + org），平台管理员（`user_type=00`）在之上叠加跨空间兜底。

## 二、角色模型：`kb_space_member.role` 四档

`team` 空间的访问档位由 `kb_space_member` 表给出：`space_id` 定空间、`user_name` 定成员（与 `da_sys_user.user_name` 同域，没有数字用户 ID），`role` 取值 `viewer` / `editor` / `publisher` / `owner`。`sop.md` 给出了四档的职责切分，且**职责边界与发布链路上的动作一一对应**：

| 角色 | 文档声明的职责（`sop.md`） | 对应动作 |
|---|---|---|
| `viewer` | 只读访问（"成员按 `viewer/editor/publisher/owner` 访问"） | 检索该空间的片段 |
| `editor` | 修改知识源、提交 PR | 产出候选变更，**不直接改变线上内容** |
| `publisher` | 审核生成结果、触发发布、回滚 | 发布（`publish-wiki`）与 `active_version` 切换 |
| `owner` | 管理空间成员、归档空间 | 成员增删、空间 `status` 变更 |

几点值得单独记住：

- **`editor` 不等于 `publisher`**：`editor` 只提交 PR，合并与发布由 `publisher` 评审后触发（`sop.md` 要求 PR 至少一名 `publisher` 评审，核对事实证据、密钥/隐私、指标 SQL 只读可执行三点）。这条分工是知识库内容链路**最关键的人工闸门**，因为 `openwiki/` 的内容最终会进入 `kb_chunks` 被有权限的用户检索到。
- **成员变更要留痕**：文档约定"发布、回滚、成员和文档变更全部写 `kb_audit`"，因此增删 `kb_space_member` 行会产生 `kb_audit` 的成员类记录（`actor`、`action`、`target_type`/`target_id`、`detail`）。排查"某人为什么能/不能检索到"时，`kb_space_member` 给"当前状态"，`kb_audit` 给"谁在什么时候改的"。
- **角色与"能力停用"是两回事**：`user_capability_prefs.enabled = 0` 是用户主动停用某个 skill/plugin/agent/mcp，与空间 ACL 无关；排查"用不了"要先区分这两者。

## 三、平台管理员兜底：`da_sys_user.user_type = '00'`

`da_sys_user.user_type` 取值 `00=管理员`、`01=普通用户`，主键是登录账号 `user_name`（没有独立数字用户 ID）。`user_type=00` 是**跨空间兜底权限**的唯一来源：平台管理员不需要 `kb_space_member` 行就能覆盖各空间，用于"跨空间兜底、处理发布事故"（`sop.md`）。

使用这条兜底时注意三点：

- **兜底只出现在权限判断里，不出现在自动化凭证里。** `sop.md` 把"不要让 CI 使用管理员账号密码或管理员 JWT"列为禁止事项，`architecture.md` 也声明 CI 只持有 `KNOWLEDGE_PUBLISH_TOKEN`（发布用 `X-Publish-Token`）。也就是说：管理员身份是**人**处理事故时的通道，CI 走的是 token 通道，两者不可互相替代。
- **禁用与删除是账号状态，不是删除空间成员。** `da_sys_user.status`（`0=正常`/`1=禁用`）与 `del_flag`（`0/1`，软删除）限制的是账号本身能否登录；它们是 ACL 之上的前置条件，不要期望改 `status` 会自动清理 `kb_space_member` 里的行。
- **管理员视角看到的检索结果比普通用户多，不能作为验证普通用户可见性的手段。** 发布后在 `/admin/knowledge` 用检索测试验证（`sop.md` 要求至少 3 个问题）时，要用**目标受众的账号**复核 `personal`/`team` 空间内容，否则管理员兜底会掩盖 `accessible_space_ids()` 解析错误。

## 四、检索隔离不变量：先解析 `space_id`，再召回

### 4.1 链路

`search_knowledge` / `retrieve_knowledge` 的六步流程（`architecture.md`「检索链路」）：

1. 读取当前用户的 `KnowledgePrincipal`；
2. `accessible_space_ids()` 查询 personal + team + org 的 `space_id` 集合；
3. 对每个空间**按 `active_version` 与 `uploads`** 查询 Milvus `kb_chunks`；
4. 合并、去重、按分数排序；
5. 返回 `snippet` / `score` / `citation`；
6. 主 Agent 只基于片段回答，并标注 `[wiki:page#section]` 或 `[doc:file#chunk]`。

```mermaid
sequenceDiagram
    participant Ag as 主 Agent / 检索工具
    participant KP as KnowledgePrincipal
    participant ACL as accessible_space_ids()
    participant DB as business_db
    participant MV as Milvus kb_chunks
    Ag->>KP: 读取当前用户主体
    KP->>ACL: 解析可访问空间
    ACL->>DB: 查 personal 本人 + team 成员角色 + org 只读
    DB-->>ACL: space_id 集合
    ACL-->>Ag: space_id 列表，作为查询条件
    Ag->>MV: 按 space_id + active_version + uploads 召回
    MV-->>Ag: 片段候选集
    Ag->>Ag: 合并 去重 按分数排序
    Ag->>Ag: 输出 snippet score citation 并标注引用
```

图说明：`space_id` 集合在**召回之前**就作为查询条件传给 Milvus，步骤 3 的过滤条件是查询的一部分，而不是对已返回候选集的事后裁剪。

### 4.2 不变量：先解析，后召回，**绝不**先召回再过滤

`architecture.md` 明确写成"检索前先解析用户可访问的 `space_id`，不会先召回再过滤"。这句话必须当作硬不变量而不是实现风格：

- **事后过滤 = 跨空间数据泄漏。** 先全局召回再按权限裁剪候选集，意味着别人的片段已经进入模型上下文或候选列表；一旦排序/裁剪逻辑有边界 bug（比如 top-k 截断后再过滤导致漏召回，或 prompt 里带上了未裁剪的片段），越权内容就会被"看见"甚至被引用。
- **事后过滤还会破坏召回质量。** 若 top-k 在全局召回阶段就被无权空间的片段占满，过滤后普通用户可能拿到远少于 k 条结果甚至空结果——表现为"检索质量下降"，实则是权限与召回顺序问题。
- **可访问的 `space_id` 是查询条件的一部分**，因此 `accessible_space_ids()` 的返回值必须完整覆盖三类空间来源；漏掉 `org` 会让所有人搜不到共享库，漏掉 `team` 成员判定会让 `editor/publisher/owner` 也都搜不到自己空间。

### 4.3 空间权限如何改变检索结果

同一句提问，不同用户拿到的片段集可以完全不同，原因有四处，排障时按此顺序核对：

1. **空间集合不同**：`personal` 只含自己的空间；`team` 取决于 `kb_space_member` 是否给了角色；`org` 对所有登录用户都在集合内；`user_type=00` 额外兜底。
2. **只召回当前生效版本**：步骤 3 限定 `active_version` 与 `uploads`。历史 `superseded` 版本的 `kb_chunks` 不会被召回——所以"回滚后旧版本内容立即可见"是行为本身，不是缓存问题；反之"新版本检索不到"要先看 `kb_space.active_version` 是否已切、是否发布失败保留了旧版本。
3. **上传文档与 Wiki 文档走同一空间边界**：`kb_document.source_type` 区分 `wiki` / `upload`，`version` 为 Wiki 版本号或字面量 `uploads`。`uploads` 文档归属某空间，因此同样受该空间的 ACL 约束；把自己的上传文档放进 `personal` 空间，别人就检索不到。
4. **文档级状态不参与 ACL**：`kb_document.status`（`draft/published/archived/stale`）与 `deleted_at`（软删除）是内容状态位，与权限正交。可见性由空间决定，被软删除或因版本切换而不在 `active_version` 上的内容不会召回，但这与"有没有权限"是两回事。

### 4.4 片段引用格式

回答必须只基于召回片段，并逐处标注来源（`architecture.md`「检索链路」）：

| 来源 | 引用格式 | 片段定位 |
|---|---|---|
| Wiki 页面 | `[wiki:page#section]` | 页面 + 小节 |
| 用户上传文档 | `[doc:file#chunk]` | 文件 + 切片序号 |

引用格式的工程含义：

- **`[wiki:...]` 与 `[doc:...]` 分别对应 `kb_document.source_type = 'wiki'` 与 `'upload'`**，因此引用既是溯源信息，也是"这条结论来自生成的 wiki 还是某个用户上传的文件"的提示。
- **`#section` / `#chunk` 必须可定位**：`wiki` 侧对应页面标题层级，`doc` 侧对应切片序号。`kb_document.source_uri` 存的是"Wiki 页面路径或上传文件名"，即 `page` / `file` 部分的来源。
- **版本切换会让引用失效。** 回滚只切换 `active_version`、不重新 embedding，若 `#section`/`#chunk` 编号随版本变化，历史会话里保存的引用可能指向旧版本内容；这也是 `sop.md` 要求回滚后用检索测试复核（"引用错误"是回滚的适用场景之一）的原因。
- **不要把引用当成权限证明**：引用字符串是模型输出的一部分，权限由召回阶段保证。审计"某个用户是否该看到某条内容"，查的是 `accessible_space_ids()` 的解析结果与 `kb_space_member`，不是引用文本。

## 五、字段速查（与 `data-dictionary.md` 保持一致）

| 表 | 字段 | 取值 | 在 ACL 中的角色 |
|---|---|---|---|
| `kb_space` | `id` | varchar | 检索过滤键（`accessible_space_ids()` 的输出） |
| `kb_space` | `slug` | varchar，唯一 | 绑定 Wiki 目录名，非过滤键 |
| `kb_space` | `type` | `personal` / `team` / `org` | 决定空间的可访问规则 |
| `kb_space` | `owner_user` | varchar | `personal` 空间的归属依据；也是 `owner` 角色的来源 |
| `kb_space` | `status` | `active` / `archived` | 归档不删除，属"存在性"而非权限 |
| `kb_space` | `active_version` | varchar | 召回时限定 Wiki 内容的版本 |
| `kb_space_member` | `space_id` + `user_name` | varchar | 成员判定的连接键 |
| `kb_space_member` | `role` | `viewer` / `editor` / `publisher` / `owner` | `team` 空间访问档位 |
| `da_sys_user` | `user_name` | varchar(30)，主键 | 成员/所有者同域账号，无数字用户 ID |
| `da_sys_user` | `user_type` | `00`=管理员，`01`=普通用户 | `00` 即跨空间兜底 |
| `da_sys_user` | `status` / `del_flag` | `0=正常`/`1` | 账号能否登录；与空间成员关系独立 |
| `kb_document` | `source_type` / `version` | `wiki`/`upload`；版本号或 `uploads` | 决定引用前缀与是否在召回版本内 |
| `kb_audit` | `action` / `actor` | 发布/回滚/成员/文档 | 权限变更与发布动作的留痕 |

一张表都不含"权限位"。**权限是"空间类型 + 成员角色 + 平台管理员兜底"的组合计算，而不是某个布尔列**——改权限矩阵时不要期望在表里找到开关字段。

## 六、修改本页相关的变更风险

- **把"先解析后召回"改成"先召回后过滤"** → 直接造成跨空间泄漏，是最高危的改动，任何情况下都不能为"提升召回数量"让步。
- **更改 `kb_space_member.role` 枚举** → 必须同步 `sop.md` 的角色职责表，并检查 `publisher` 评审与发布/回滚动作的授权判定是否覆盖新值；漏改会让新角色"无权可做"或"无约束可做"。
- **更改 `kb_space.type` 枚举** → 三类空间的 `accessible_space_ids()` 来源固定为 personal + team + org，新增类型必须显式接入解析逻辑，否则该空间对所有非管理员**静默不可检索**。
- **更改 `kb_space.slug`** → 断掉目录映射，影响入库定位；改 `kb_space.id` 则会破坏所有历史关键词与 `accessible_space_ids()` 的一致性。
- **新增空间后忘记建成员关系** → `team` 空间对所有人（除管理员）不可检索，表现为"发布成功但搜不到"，这是最常见的一类"权限导致检索为空"。
- **改权限模型后复核方式** → 用**普通用户账号**在 `/admin/knowledge` 做检索测试，不要用管理员账号（兜底会掩盖问题），并分别验证 `personal`（他人不可见）、`team`（各角色）、`org`（只读可见）三类场景。

## 相关页面

- [知识库端到端架构与发布入库链路](../architecture/publish-and-ingest-pipeline.md)：`active_version` 切换、回滚与"只召回当前生效版本"的上游因果。
- [业务数据模型（business_db）](business-data-model.md)：`kb_space` / `kb_space_member` / `kb_document` / `da_sys_user` 的字段级语义与易混淆点。
- [指标口径与统计 SQL](metric-definitions.md)：「知识空间文档数」等依赖 `kb_space.status` 与版本过滤的口径。
