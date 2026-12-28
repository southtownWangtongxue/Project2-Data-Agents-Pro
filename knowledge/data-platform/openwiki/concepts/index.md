# 文件

- [业务数据模型（business_db）](business-data-model.md) - 汇总 business_db 中用户认证、会话与事件、知识库、审批与偏好四组共 11 张表的主键、枚举取值、软删除与 append-only 约束，并标注指标 SQL 与运维排障中最常见的易混淆点。
- [知识空间、权限与检索隔离](knowledge-spaces-and-acl.md) - 说明 personal/team/org 三类知识空间、viewer/editor/publisher/owner 四类角色、平台管理员(user_type=00)兜底的权限模型，以及检索前先由 accessible_space_ids() 解析可访问空间、再由 KnowledgePrincipal 过滤的隔离不变量与片段引用格式。
- [指标口径与统计 SQL](metric-definitions.md) - 汇总 DataAgent Pro 运营看板的 8 个基础指标的统计 SQL 与口径边界，覆盖时间窗口约定、归档与软删除排除项、tool_chain 事件数语义、跨周期分子偏差，以及 null 指标显示为“—”的报表约定。
