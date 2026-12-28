# 基于 Codex Harness 的 DataAgent Pro 优化设计

> 状态：已与用户确认总体结构、核心数据流和验收边界（2026-12-28）。
> 实施步骤见 `docs/plans/2026-12-28-codex-harness-optimization.md`。

## 1. 目标与原则

目标是在保留现有 FastAPI + Deep Agents 主路径的前提下，吸收 Codex Harness 的五项能力：统一工具治理、可恢复人工交互、完整历史与模型窗口分离、可信扩展、受控长期记忆。

原则：

1. 不重写 `stream_harness → deepagents → tools → SSE` 主循环，不改用 Rust，不拆独立控制面。
2. 先修真实缺口，再引入抽象；每阶段独立开关、独立验收、独立回滚。
3. 用户身份和权限只由服务端注入，模型不能通过参数指定身份。
4. 完整结果不等于未脱敏结果；持久化内容必须先经过授权与脱敏。
5. SSE 协议只增不改，现有客户端继续工作。
6. 默认只做编译级自动检查；功能验收由用户按手工用例执行，并覆盖真实 SSE/DB。

## 2. 当前依据与主要缺口

| 当前实现 | 位置 | 需要解决的问题 |
|---|---|---|
| Deep Agents 单例装配、工具白名单和 SQL 闸门 | `backend/app/harness/agent_factory.py` | 主循环已稳定，不重写；策略仍分散 |
| 工具超时、异常和截断 | `backend/app/core/tool_pipeline.py` | 错误被字符串化，缺少统一风险、权限和调用身份 |
| SQL 审批与编辑 | `backend/app/harness/sql_gate_middleware.py`、`backend/app/api/v1/approve.py` | 编辑后 SQL 未重新检查；审批只覆盖 SQL |
| 进程内审批 waiter | `backend/app/core/hitl.py` | 多 worker、断线和进程重启恢复不足 |
| 审批审计 | `backend/app/models/approval.py` | 有决策审计，没有独立审批请求状态机 |
| 全局业务库 Engine | `backend/app/db/session.py` | 查询未携带用户级表/列权限；连接串日志可能暴露凭据 |
| 敏感结果脱敏函数 | `backend/app/agents/security.py` | Harness `run_sql` 未接线，且函数会原位修改数据 |
| 两级上下文压缩 | `backend/app/harness/context_budget.py`、`middleware/context_compression.py` | 预览可能丢失证据，估算与真实 usage 尚未闭环 |
| 事件溯源与投影 | `backend/app/core/event_sourcing.py` | 是双轨上下文的良好基础，审批和结果引用需补齐 |
| 插件清单与 Hook | `backend/app/core/plugins.py` | `run_hooks()` 无调用点；字符串 Shell 执行；缺少内容信任 |
| 旧三层记忆 | `backend/app/core/memory_layer.py` | 未进入 Harness 主链路，用户标识写死，不应直接扩建 |

## 3. 方案取舍

### 3.1 已选：渐进增强

保留当前服务形态，以兼容模块逐步迁移。收益最早、影响面可控，每个阶段都能恢复原行为。

### 3.2 暂不选：先重写统一工具运行时

先建完整 Registry 再迁移所有工具，结构整齐但会推迟安全修复，并同时影响 SQL、知识、图表、MCP 和插件。

### 3.3 暂不选：独立 app-server 控制面

独立会话与执行控制面适合多客户端、多执行节点，但当前单产品形态下会增加部署、协议和运维成本。

## 4. 目标结构

```text
JWT 用户
  → Request Principal（用户、角色、数据源权限）
  → Deep Agents 主循环
      → ActionMiddleware
          → ToolPolicy：allow / ask / deny
          → DataPolicy：表、列、受控视图、脱敏
          → ApprovalService：持久请求 + Redis 通知
          → Tool Handler
          → ArtifactStore：授权后完整结果
          → Model Projection：摘要、预览、artifact_id
      → ContextManager：固定事实、成对工具消息、压缩
  → SSE / MySQL 事件投影 / 审批与结果审计
```

插件 Hook、子代理和长期记忆都经过相同身份与策略边界，不另开绕过通道。

## 5. 核心契约

### 5.1 DataPrincipal

服务端请求级 ContextVar，参考 `knowledge/principal.py`，至少包含：

- `user_name`、`user_type`、角色集合；
- 可用数据源；
- 可访问表或受控视图；
- 列级拒绝/脱敏规则；
- 是否管理员及是否允许审批。

身份缺失时，普通只读工具按兼容模式处理；严格数据策略启用后必须 deny-by-default。

### 5.2 ActionCall 与 PolicyDecision

每次工具调用关联 `action_id`、`thread_id`、`run_id`、`turn_index`、`tool_call_id`、工具名、参数摘要、来源和创建时间。策略返回 `allow / ask / deny`、原因、风险、审批范围和策略版本。

`action_id` 用于 SSE、审批、审计和结果引用关联；模型不能提供或覆盖这些字段。

### 5.3 ApprovalRequest

新表 `approval_requests` 与现有 `approval_records` 分工：

- `approval_requests`：当前请求、参数摘要、风险、状态、过期时间、恢复所需 `run_id`。
- `approval_records`：谁在何时作出什么决定，继续作为 append-only 审计。

状态只允许：`pending → approved / rejected / edited / expired / cancelled`，随后可记录 `resuming / completed / failed`。决策通过条件更新保证只能消费一次。

### 5.4 ResultArtifact

保存经过授权与脱敏后的完整工具结果（仍受现有 200 行、1MB 等资源上限约束），包含所有者、会话、调用编号、内容摘要、行数、过期时间和内容哈希。模型接收字段、行数、预览和 `artifact_id`，读取时重新校验所有者或管理员权限。

## 6. 核心数据流

### 6.1 普通调用

模型调用 → 服务端 Principal → Action/DataPolicy → 执行 → 脱敏 → 完整结果入库 → 模型预览 → SSE。

`get_table_schema` 在语义检索后、返回 DDL 前做权限过滤；`run_sql` 必须再次检查，不能信任上游过滤。

### 6.2 审批调用

1. 持久化 `pending` 请求和参数摘要，然后中断图执行。
2. 活跃 SSE 通过 Redis pub/sub 收到通知，本地 waiter 只负责唤醒，数据库是决策事实来源。
3. 无活跃 SSE 时，使用请求中的 `run_id` 和 Redis checkpointer 后台恢复 Harness；最终富事件进入现有 `session_events`，前端轮询状态并刷新历史。
4. Redis checkpointer 不可用且 durable HITL 开启时，需要审批的动作失败关闭，只读分析继续可用。
5. 恢复前检查 `action_id` 是否已执行，防止写操作重复。

### 6.3 编辑 SQL

编辑后的 SQL 作为新的待验证输入：重新执行分类、数据权限和资源检查。分类失败或权限越界直接拒绝；风险或目标对象扩大时要求再次确认，不能沿用原审批静默放行。

### 6.4 断线与重启

活跃流断开后，审批请求仍可查询和决策。恢复结果通过事件投影获取，不要求原 SSE 连接必须存活。只有 Redis checkpointer 中仍存在图状态时才允许恢复；过期请求明确标记失败或过期，不伪装成功。

## 7. 数据权限边界

1. 第一阶段使用 SQL AST 做语句、表和列检查，禁止仅凭正则判断复杂 SQL。
2. MySQL 行级隔离优先通过管理员审核的受控视图；PostgreSQL 可使用 RLS。首版不实现任意 SQL 字符串行过滤拼接。
3. 数据库账号仍应最小权限；审批不是只读账号的替代品。
4. 表结构、查询、结果、导出和 artifact 下载都执行同一权限规则。
5. 完整 artifact 只存授权后、脱敏后的内容，日志不记录密码、完整敏感参数或完整敏感 SQL。

## 8. 上下文与验证闭环

- 保留现有 70% 工具裁剪、85% 摘要和 `/compact`，逐步增加固定事实与 artifact 引用。
- 工具调用和结果必须成对；裁剪继续复用消息 ID。
- 用户问题、已授权表结构、SQL、列定义、关键汇总和审批结论优先保留。
- 使用真实 usage 校准本地估算；估算仍只用于预算，不用于计费。
- 不新增固定工作流节点；通过工具错误类型和 SOP 强化“观察错误 → 修正 → 重查 → 验证”。
- Provider 重试前检查工具执行状态，防止重复副作用。

## 9. 插件、子代理与记忆

### 9.1 插件

先接线 `PreToolUse / PostToolUse / PreCompact / PostCompact / SessionEnd`。同步 Hook 才能阻断，异步 Hook 只做审计。新 Hook 清单使用参数数组、`shell=False`、环境变量白名单和超时。清单及脚本内容摘要是信任依据，变更后重新审核；旧字符串命令默认不启用。

### 9.2 子代理

只用于资料检索、表结构探索、报告复核等边界清晰任务。自定义子代理不自动继承 Skills 或工具；按名称解析明确白名单，默认无写 SQL、插件管理和权限修改能力。调用输入必须完整，预算通过中间件和图配置限制。

### 9.3 长期记忆

独立开关，默认关闭。第一期只支持显式保存的用户偏好和经确认的团队指标口径，不自动从所有会话抽取。记录作用域、来源、创建/最近使用时间、状态和删除标记；个人记忆仅本人可用，团队记忆由有权限角色维护。业务行数据、审批密文和敏感原始结果不得进入记忆。

## 10. 错误处理与可观测性

- 业务错误：结构化返回模型，可修正。
- 基础设施错误：有限重试，带退避；副作用工具先查执行记录。
- 权限、审批和策略错误：不自动重试。
- 超时/取消：同时取消底层任务或数据库查询，不能只停止等待。
- 所有阶段记录 `action_id`、耗时、结果状态、策略版本和 artifact 引用。
- 评估指标：回答成功率、无效工具调用、平均耗时、Token、压缩后证据完整率、越权拦截率、审批恢复率和重复副作用数（目标为 0）。

## 11. 阶段、开关与回滚

| 阶段 | 内容 | 建议开关 |
|---|---|---|
| P0 | 编辑 SQL 重验、脱敏、日志去敏 | 无行为开关；脱敏可配置 |
| P1 | DataPrincipal、表/列权限、受控视图 | `DATA_POLICY_ENABLED=false` |
| P2 | 持久审批、Redis 通知、断线恢复 | `DURABLE_HITL_ENABLED=false` |
| P3 | Action runtime、结构化结果 | `ACTION_RUNTIME_ENABLED=false`，先 shadow |
| P4 | Artifact 与上下文固定事实 | `RESULT_ARTIFACTS_ENABLED=false` |
| P5 | 插件 Hook 信任、子代理最小权限 | `PLUGIN_HOOKS_V2_ENABLED=false` |
| P6 | 显式长期记忆 | `LONG_TERM_MEMORY_ENABLED=false` |

回滚按相反顺序关闭开关。新增表保留，不删除历史审批、审计或 artifact；旧代码路径在至少一个完整验收周期后再考虑移除。

## 12. 验收策略

自动检查仅包括后端编译/导入和前端 TypeScript/生产构建，不主动运行全量单测。用户手工验收必须覆盖：

1. 普通查询完整事件序列：`thread_id → tool_call → sql → result → token → usage → done`。
2. 无权限表/列、artifact 越权访问、日志敏感信息。
3. 审批通过、拒绝、编辑升级、重复提交、过期、非管理员审批。
4. 双 worker、SSE 断线、后端重启后的恢复，以及 Redis checkpoint 过期。
5. 大结果、压缩后证据完整、工具调用/结果配对、取消与超时。
6. Hook 阻断、超时、脚本变更重新信任、子代理权限隔离。
7. 个人/团队记忆隔离、删除和开关关闭后的零注入。

## 13. 非目标

- 不重写 legacy 13 节点图，不为其新增能力。
- 不实现 Codex 式本地 OS 沙箱来替代数据库授权。
- 不允许模型自动审批高风险写 SQL。
- 不在首期建设公开插件市场或全自动长期记忆整理。
- 不为支持写操作而放宽默认只读 SOP；是否开放写操作仍是独立产品与安全决策。
