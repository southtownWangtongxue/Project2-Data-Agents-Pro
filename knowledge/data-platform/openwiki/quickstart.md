---
type: quickstart
title: Quickstart：本仓库导航
description: 本仓库是 DataAgent Pro 的知识库文档源（不含应用源码），本页给出按任务路由的入口链接，指向架构链路、数据模型、指标口径、发布运维、SQL 审批与 OpenWiki CI 各页面。
tags: [quickstart, navigation, knowledge-base, index]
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

# Quickstart：本仓库导航

**这不是应用源码仓库。** 本仓库只承载 DataAgent Pro 的**知识库文档源**（业务数据字典、指标口径、运维 SOP）以及一个用于刷新文档 wiki 的 GitHub Actions 工作流。仓库内不含后端、发布 API、Ingest 或检索服务的实现代码，因此所有关于运行时的描述都以文档声明的设计约定为准。

## 编辑对象与生成物边界

- **唯一需要人工编辑的是知识源**：设计上位于 `knowledge/data-platform/source/`；在当前检出中该路径并不存在，实际承载知识源的三个文件是 `data-dictionary.md`、`metrics.md`、`sop.md`。
- **`openwiki/` 是生成物**：由 CI 中的 `openwiki code --update` 产出（含 `.page-manifest.json`、`.run.json` 等运行状态）。不要手工编辑生成页面，改知识源后由 OpenWiki 重新生成。
- `AGENTS.md` 给出了同样的约定：生成的 wiki 是"按需检索"的证据索引，不是开工必读；没有检索工具时才读本页并沿链接跳转。

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart LR
    SRC["知识源<br/>data-dictionary.md / metrics.md / sop.md"] --> CI["OpenWiki Update 工作流<br/>Node 22 + openwiki@0.7.2"]
    CI --> WIKI["openwiki/*.md<br/>（生成物，勿手改）"]
    WIKI --> USE["按本页路由阅读"]
```

图说明：人工只改左侧知识源，中间产物由 CI 生成，本页只是阅读生成物的入口。

## 任务路由表

| 你要做的事 | 先读哪页 | 权威依据 |
|---|---|---|
| 了解整体链路：知识源 → CI → 发布 API → Ingest → Milvus → 检索回答 | [知识库端到端架构与发布入库链路](architecture/publish-and-ingest-pipeline.md) | `architecture.md`、`sop.md` |
| 写 SQL / 排障 / 改知识源前确认表结构与字段枚举 | [业务数据模型（business_db）](concepts/business-data-model.md) | `data-dictionary.md` |
| 确认某个指标怎么算、边界在哪 | [指标口径与统计 SQL](concepts/metric-definitions.md) | `metrics.md` |
| 弄清谁能检索到哪些空间、角色与管理员兜底 | [知识空间、权限与检索隔离](concepts/knowledge-spaces-and-acl.md) | `architecture.md`、`data-dictionary.md` |
| 发布知识库、切换版本、回滚、处理发布事故 | [知识库发布、回滚与事故处理 SOP](operations/release-rollback-sop.md) | `sop.md` |
| 判断 SQL 风险等级与审批要求 | [高危 SQL 分级与审批流程](operations/high-risk-sql-approval.md) | `sop.md`、`data-dictionary.md` |
| 调整定时生成、改模型/密钥、理解失败仍开 PR | [OpenWiki 生成与 GitHub Actions 定时更新](integrations/openwiki-ci-update.md) | `.github/workflows/openwiki-update.yml`、`AGENTS.md` |

## 三条最常被问到的路径

1. **"我想改文档"** → 改 `data-dictionary.md` / `metrics.md` / `sop.md`，提 PR 由 `publisher` 评审，合并后由 CI 刷新 `openwiki/`，再走发布流程（见 [发布与回滚 SOP](operations/release-rollback-sop.md)）。
2. **"这个数字怎么算"** → 先看 [指标口径与统计 SQL](concepts/metric-definitions.md) 的口径说明，字段含义回查 [业务数据模型](concepts/business-data-model.md)；注意 `archived=0`、软删除 `deleted_at`、`kb_wiki_version.status` 这类过滤条件。
3. **"谁能看到这条知识"** → 检索在召回之前就解析可访问空间，而不是先召回再过滤，详见 [知识空间、权限与检索隔离](concepts/knowledge-spaces-and-acl.md)。

## 需要留意的仓库现实

- 文档引用的 `knowledge/data-platform/source/`、`/admin/knowledge`、`publish-wiki`、`X-Publish-Token` 等均为**设计约定**，当前检出不包含其实现。
- 仓库内唯一的工作流是 `.github/workflows/openwiki-update.yml`，触发方式只有定时（`0 8 * * *`）与手动 `workflow_dispatch`，**没有 `push` 触发**——知识源改动不会实时进入 wiki。
