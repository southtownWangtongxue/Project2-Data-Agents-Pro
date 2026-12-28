# 文件

- [高危 SQL 分级与审批流程](high-risk-sql-approval.md) - 定义 SQL 的四级风险分类（允许 / 记录审计 / 必须审批 / 直接拒绝）、Agent 发出 approval_required 后的审批与终止分支、approval_records 的记录字段，以及"审批人不得自批"这一人工约束及其可审计性边界。
- [知识库发布、回滚与事故处理 SOP](release-rollback-sop.md) - 把 sop.md 中的知识库发布角色分工、七步标准发布流程、回滚步骤（只切换 active_version 而不重新 embedding）、禁止事项与四类发布事故处置整理为可执行操作手册，并用状态图说明 kb_wiki_version 的生命周期。
