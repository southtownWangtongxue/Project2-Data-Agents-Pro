# 知识库空间与权限

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/app/knowledge/access.py`、`backend/app/api/v1/knowledge_api.py`、`backend/app/models/knowledge.py`。

## 空间类型

| 类型 | 典型用途 | 默认可访问 |
|---|---|---|
| `personal` | 用户上传的文档 | 仅空间所有者 |
| `team` | 部门/项目知识库 | 空间成员 |
| `org` | 数据字典、指标口径、SOP | 所有登录用户只读 |

## 角色

`viewer < editor < publisher < owner`；平台管理员（`user_type=00`）隐式 owner。

| 角色 | 检索 | 上传草稿 | 发布/回滚 | 管理成员 |
|---|---:|---:|---:|---:|
| viewer | ✅ | ❌ | ❌ | ❌ |
| editor | ✅ | ✅ | ❌ | ❌ |
| publisher | ✅ | ✅ | ✅ | ❌ |
| owner | ✅ | ✅ | ✅ | ✅ |

## 检索鉴权

1. `KnowledgePrincipal` 从请求上下文取得当前 `user_name`，模型不能传入；
2. `accessible_space_ids()` 计算 personal + team 成员 + org；
3. 每个空间按 `active_version` 和 `uploads` 查询 `kb_chunks`；
4. 无身份时仅允许 org，防止 legacy 路径越权；
5. 找不到权限直接返回空结果/403，不做“先召回再过滤”。

## 数据模型

- `kb_space`：空间、所有者、active_version；
- `kb_space_member`：用户与角色；
- `kb_document`：按版本保留文档行；
- `kb_wiki_version`：building/published/failed/superseded；
- `kb_audit`：发布、回滚、成员和文档操作审计。

## 迁移

旧 `kb_<user>` collection 通过 `backend/scripts/migrate_kb_v2.py` 迁移到
personal 空间；旧 `knowledge_base` 迁移到 `org-general`。迁移前备份 Milvus。
