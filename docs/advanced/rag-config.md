# RAG 与知识库配置

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/app/rag/*`、`backend/app/knowledge/*`、`backend/app/api/v1/knowledge_api.py`、`backend/app/core/config.py`。

DataAgent Pro 的知识库由「共享 Wiki + 个人文档 + 空间 ACL」组成，使用 Milvus
存储向量、DashScope 生成 embedding。与旧版单 collection RAG 相比，当前版本支持
空间隔离、版本发布、引用和回滚。

## 1. 架构

```text
knowledge/<space_slug>/source/     人工维护的知识源
        │ OpenWiki（CI）
        ▼
knowledge/<space_slug>/openwiki/   Markdown + .claims + manifest
        │ publish-wiki
        ▼
kb_chunks（Milvus：space_id/doc_id/status/version）
        │
用户提问 → KnowledgePrincipal → 可访问空间过滤 → 引用回答
```

个人上传文档写入 `kb_document`（`source_type=upload`，`version=uploads`），与
Wiki 版本并存；检索只返回 `published` 且属于 `active_version`（或 `uploads`）的片段。

## 2. 环境变量

```ini
# Milvus
MILVUS_HOST=localhost
MILVUS_PORT=19530
KNOWLEDGE_COLLECTION_NAME=kb_chunks

# Embedding（默认阿里云 DashScope）
DASHSCOPE_API_KEY=sk-xxx
EMBEDDING_MODEL=qwen3.7-text-embedding-flash
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_BATCH_SIZE=10
# 可选；不填时自动复用 DASHSCOPE_API_KEY
# EMBEDDING_API_KEY=

# Wiki 产物根目录：本地 backend/ 下为 ../knowledge，容器内 /app/knowledge
KNOWLEDGE_WIKI_ROOT=../knowledge
# CI 发布 token；不要使用管理员 JWT
KNOWLEDGE_PUBLISH_TOKEN=<openssl rand -base64 32>
```

> `qwen3.7-text-embedding-flash` 输出 **1024 维**。更换为不同维度模型时，必须删除并
> 重建 `kb_chunks`，否则 Milvus 会因维度不一致拒绝写入。

## 3. 空间与权限

| 空间 | 默认可访问 |
|---|---|
| `personal` | 仅所有者 |
| `team` | 空间成员 |
| `org` | 所有登录用户只读 |

角色：`viewer < editor < publisher < owner`；平台管理员（`user_type=00`）跨空间。

- 检索先解析用户可访问的 `space_id`，再查 Milvus；
- 客户端不能传任意 `space_id` 绕过权限；
- 无身份（legacy/系统）只允许 org；
- 成员变更实时生效，不依赖重新索引。

## 4. 上传个人文档

```bash
curl -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@contract.pdf" \
  http://localhost:8001/api/v1/knowledge/spaces/personal-<user>/documents
```

- 支持 `pdf/docx/md/txt/py/json/csv`；
- 解析 → 切片 → embedding → `kb_chunks`；
- 上传使用 `uploads` 版本，不参与 Wiki 版本回滚。

## 5. 发布 Wiki

```bash
# 本地目录发布（后端与 knowledge/ 同机）
curl -X POST \
  -H "X-Publish-Token: $KNOWLEDGE_PUBLISH_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"version":"20261102-1","commit_sha":"<sha>"}' \
  http://localhost:8001/api/v1/knowledge/spaces/<space_id>/publish-wiki

# CI 归档发布（推荐；不依赖共享文件系统）
curl -X POST \
  -H "X-Publish-Token: $KNOWLEDGE_PUBLISH_TOKEN" \
  -F "version=20261102-1" \
  -F "commit_sha=<sha>" \
  -F "archive=@openwiki-data-platform.zip" \
  http://localhost:8001/api/v1/knowledge/spaces/by-slug/data-platform/publish-wiki/archive
```

发布语义：

- `building → published`，成功才切换 `active_version`；
- 失败标记 `failed`，旧版本保留；
- 回滚只切换 `active_version`，不重新 embedding；
- 发布/回滚/成员/文档变更写 `kb_audit`。

## 6. 检索与引用

- `retrieve_knowledge(query)`：只返回 `snippet/score/citation`，不调 LLM；
- `search_knowledge(query)`：兼容旧调用，生成带引用回答；
- 引用格式：`wiki:concepts/metrics.md#会话数` 或 `doc:合同.pdf#chunk-3`；
- 主 Agent 不应在无证据时编造知识库内容。

## 7. 验证

```bash
curl -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"会话数口径是什么","top_k":3}' \
  http://localhost:8001/api/v1/knowledge/search
```

预期返回 `hits`，每条包含 `snippet/score/citation`。

## 8. 常见问题

| 现象 | 排查 |
|---|---|
| `向量写入不完整: 0/N` | 检查 `DASHSCOPE_API_KEY`、`EMBEDDING_BASE_URL`、模型名 |
| 检索为空 | 检查空间是否有 `active_version`、用户是否有权限、collection 是否有数据 |
| 发布 401 | `X-Publish-Token` 与后端 `KNOWLEDGE_PUBLISH_TOKEN` 不一致 |
| 发布 400 路径错误 | 归档 zip 必须使用相对路径；不能包含 `..` |
| 维度不匹配 | 更换 embedding 模型后删除并重建 `kb_chunks` |

GitOps 生成/评审/回滚细节见 [知识库 OpenWiki 文档](../knowledge/openwiki.md)；
角色矩阵见 [权限文档](../knowledge/permissions.md)。
