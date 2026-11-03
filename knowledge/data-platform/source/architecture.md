# DataAgent Pro 知识库架构

## 组件

```text
知识源 knowledge/data-platform/source/
        │
        ▼
OpenWiki（CI，Node 22）
        │  openwiki/*.md + .claims/
        ▼
发布 API（X-Publish-Token）
        │
        ▼
Python Wiki Ingest → Milvus kb_chunks
        │
        ▼
KnowledgePrincipal → ACL 过滤 → 引用回答
```

## 空间与权限

- `personal`：每个用户自动创建，只有本人可检索；
- `team`：成员按 `viewer/editor/publisher/owner` 访问；
- `org`：所有登录用户只读；
- 平台管理员（`user_type=00`）跨空间兜底；
- 检索前先解析用户可访问的 `space_id`，不会先召回再过滤。

## 检索链路

1. `search_knowledge` / `retrieve_knowledge` 读取 `KnowledgePrincipal`；
2. `accessible_space_ids()` 查询 personal + team + org；
3. 每个空间按 `active_version` 和 `uploads` 查询 Milvus；
4. 合并、去重、按分数排序；
5. 返回 `snippet/score/citation`；
6. 主 Agent 只基于片段回答，并标注 `[wiki:page#section]` 或 `[doc:file#chunk]`。

## 版本模型

- 每次 GitOps 发布生成一个 `kb_wiki_version`；
- 发布成功才更新 `kb_space.active_version`；
- 发布失败保留旧版本；
- 回滚只切换 `active_version`，不重新 embedding；
- embedding 模型或维度变化必须重建 `kb_chunks`。

## 安全边界

- CI 只持有 `KNOWLEDGE_PUBLISH_TOKEN`，不持有管理员 JWT；
- `KNOWLEDGE_WIKI_ROOT` 之外的路径一律拒绝；
- Wiki 目录对后端只读；
- 发布、回滚、成员和文档变更全部写 `kb_audit`。
