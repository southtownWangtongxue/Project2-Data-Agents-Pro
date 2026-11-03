---
type: architecture
title: DataAgent Pro 知识库架构
tags: [架构, 知识库, ACL, RAG]
generated:
  by: openwiki/0.7.2
  at: "2026-11-02T00:00:00Z"
sources:
  - repo://knowledge/data-platform/source/architecture.md
---

# DataAgent Pro 知识库架构

## 数据流

```text
knowledge/data-platform/source/
  → OpenWiki（CI）
  → openwiki/*.md + .claims/
  → publish API
  → Python wiki_ingest
  → Milvus kb_chunks
  → KnowledgePrincipal + ACL
  → 引用回答
```

## 空间与 ACL

- `personal`：仅所有者；
- `team`：成员按 `viewer/editor/publisher/owner`；
- `org`：所有登录用户只读；
- 平台管理员跨空间。

检索先解析可访问 `space_id`，再查 Milvus，不做“先召回再过滤”。

## 检索

`search_knowledge` 与 `retrieve_knowledge` 从 `KnowledgePrincipal` 获取用户，不信任模型传入的 `user_name`。

每个空间按 `active_version` 和 `uploads` 查询，合并后返回 `snippet/score/citation`。

## 版本

- 发布生成 `kb_wiki_version`；
- 成功才切换 `active_version`；
- 失败保留旧版本；
- 回滚只切换指针；
- embedding 维度变化必须重建 `kb_chunks`。

## 安全

CI 只持有 `KNOWLEDGE_PUBLISH_TOKEN`；发布、回滚、成员和文档变更写 `kb_audit`；Wiki 目录对后端只读。
