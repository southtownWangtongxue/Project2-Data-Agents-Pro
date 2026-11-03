# DataAgent Pro 运维 SOP

本文档定义知识库发布、SQL 审批和高危操作的处理流程。

## 知识库发布

### 角色

| 角色 | 职责 |
|---|---|
| `editor` | 修改知识源、提交 PR |
| `publisher` | 审核生成结果、触发发布、回滚 |
| `owner` | 管理空间成员、归档空间 |
| 平台管理员 | 跨空间兜底、处理发布事故 |

### 标准流程

1. 在 `knowledge/data-platform/source/` 修改数据字典、指标口径或 SOP；
2. 本地或 CI 运行 OpenWiki 更新，生成 `openwiki/`；
3. 提交 PR，至少一名 `publisher` 评审：
   - 事实是否有 `source/` 证据；
   - 是否包含密钥、个人隐私、未脱敏数据；
   - 指标 SQL 是否能在只读库执行；
4. 合并到主分支；
5. CI 调用 `publish-wiki`，携带版本号和 commit SHA；
6. 发布后在 `/admin/knowledge` 用检索测试验证至少 3 个问题；
7. 发布失败时保留旧 `active_version`，修复后重试，不要删除历史版本。

### 回滚

适用场景：新版本内容错误、引用错误、检索质量明显下降。

1. 打开空间详情 → 版本与发布；
2. 选择上一个 `published` 版本；
3. 执行回滚，确认 `active_version` 已切换；
4. 用检索测试验证；
5. 记录回滚原因到审计备注。

回滚只切换 `active_version`，不会重新 embedding。

### 禁止事项

- 不要把 `.env`、API Key、数据库密码写入 Wiki；
- 不要让 CI 使用管理员账号密码或管理员 JWT；
- 不要手工修改已发布的历史版本；
- 不要在同步进行中重复触发发布。

## SQL 审批

### 风险分级

| 级别 | 示例 | 处理 |
|---|---|---|
| 低 | `SELECT` 单表、带 `LIMIT` | 允许 |
| 中 | 多表 JOIN、聚合、跨 schema 只读 | 允许，记录审计 |
| 高 | `UPDATE/DELETE/INSERT`、DDL、无 `WHERE` 更新 | 必须审批 |
| 禁止 | 删库、提权、读取系统凭据 | 直接拒绝 |

### 审批流程

1. Agent 识别高危 SQL，发出 `approval_required`；
2. 审批人核对 SQL、目标表、影响行数；
3. `approve` 后继续执行；`reject` 记录原因并终止；
4. 审批结果写入 `approval_records`，包含 `task_id`、审批人和意见；
5. 审批人不得批准自己的高危操作。

## 发布事故处理

1. 先确认 `kb_wiki_version` 最新版本状态；
2. `failed`：检查后端日志和 embedding 返回；修复后重试同版本；
3. `published` 但内容错误：立即回滚到上一版本；
4. `active_version` 指向不存在版本：手工切回最近一个 `published`；
5. 所有操作写入 `kb_audit`，并在交接文档记录。
