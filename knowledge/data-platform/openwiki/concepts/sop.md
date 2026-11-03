---
type: sop
title: DataAgent Pro 运维 SOP
tags: [SOP, 发布, 审批, 回滚]
generated:
  by: openwiki/0.7.2
  at: "2026-11-02T00:00:00Z"
sources:
  - repo://knowledge/data-platform/source/sop.md
---

# DataAgent Pro 运维 SOP

## 知识库发布

角色：`editor` 修改源文档，`publisher` 审核并发布，`owner` 管理成员，平台管理员兜底。

标准流程：

1. 修改 `knowledge/data-platform/source/`；
2. 运行 OpenWiki 生成 `openwiki/`；
3. 提交 PR，`publisher` 审核事实、证据、敏感信息；
4. 合并主分支；
5. CI 调用 `publish-wiki`，携带 `version` 与 `commit_sha`；
6. 在 `/admin/knowledge` 检索测试至少 3 个问题；
7. 失败保留旧 `active_version`，修复后重试。

## 回滚

1. 进入空间详情 → 版本与发布；
2. 选择上一个 `published` 版本；
3. 回滚并确认 `active_version`；
4. 检索验证；
5. 记录原因到审计。

回滚只切换版本指针，不重新 embedding。

## 禁止事项

- 不把 `.env`、API Key、数据库密码写入 Wiki；
- CI 不使用管理员 JWT；
- 不手工修改历史已发布版本；
- 不在同步中重复触发发布。

## SQL 审批

低风险：单表只读、带 `LIMIT`，允许。

中风险：多表 JOIN、聚合、跨 schema 只读，允许并记录审计。

高风险：`UPDATE/DELETE/INSERT`、DDL、无 `WHERE` 更新，必须审批。

禁止：删库、提权、读取系统凭据。

审批结果写入 `approval_records`；审批人不得批准自己的高危操作。

## 发布事故

- 查 `kb_wiki_version` 状态；
- `failed` 查日志、修复后重试；
- 内容错误立即回滚；
- `active_version` 异常时切回最近 `published`；
- 所有操作写 `kb_audit`。
