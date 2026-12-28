# 文档系统设计与写作规范

> **状态**：现行 · **最后核对**：2026-11-12
> 本文是文档系统的“宪法”：新增、修改、归档文档前先读这里。

## 1. 要解决的问题

本项目文档曾经出现三类典型问题：

1. **架构文档停在 legacy**：`architecture.md` / `workflow.md` 把 13 节点 LangGraph 写成当前主路径，而代码早已切到 Harness 主循环；新同学按文档找 `clarify_plan`，在 `app/graph/` 里读到的是不再维护的代码。
2. **计划、测试报告混入现行文档**：`docs/plans/`、`docs/qa/`、`NEXT_STEPS.md` 是某个时间点的过程产物，却被导航当作长期文档，读者无法判断“现在还算不算数”。
3. **“最后更新”不可信**：日期只说明有人改过文件，不说明内容被核对过；有些页面改了日期但事实仍是旧的。

因此新文档系统不追求“文档更多”，而是保证三件事：**单一事实源、状态可判定、过期有去处**。

## 2. 信息架构

顶层按“读者要做什么”划分，而不是按团队/时间划分：

| 分区 | 回答的问题 | 典型文档 |
|---|---|---|
| **上手** | 怎么在本地跑起来、怎么部署 | `guide/quick-start`、`guide/deployment` |
| **理解系统** | 系统由什么组成、一次请求怎么跑 | `guide/architecture`、`guide/runtime` |
| **使用与集成** | 怎么调 API、怎么接库、怎么配置安全 | `api/*`、`advanced/*` |
| **知识库** | 空间/权限、GitOps 发布 | `knowledge/*` |
| **二次开发** | 怎么改 Agent、前端、文档 | `develop/*` |
| **归档** | 历史上做过什么、为什么被替代 | `archive/*` |

`docs/reference/` 只放**跨领域的现行参考规范**（如对话 UI 对齐规范），不放进“差距分析/研究报告”这类时间点产物。

## 3. 四类文档（Diátaxis）

| 类型 | 目的 | 写法 | 本项目示例 |
|---|---|---|---|
| **教程** | 带读者完成一次成功 | 按步骤、可复制、少解释 | `quick-start` |
| **操作指南** | 解决一个具体任务 | 前提 → 步骤 → 验证 → 排错 | `deployment`、`database-access`、`rag-config` |
| **参考** | 查事实 | 表格、字段、端点、约束 | `chat-api`、`permissions` |
| **解释** | 帮助理解 | 背景、权衡、边界 | `architecture`、`runtime`、`security` |

不要在一篇里混合四种目标。教程里不要塞完整 API 表；参考里不要写“为什么”。

## 4. 状态元数据

每篇现行文档开头必须有：

```markdown
> **状态**：现行 · **最后核对**：YYYY-MM-DD
> **核对依据**：`path/to/code`、`path/to/other`
```

规则：

- **最后核对**不是“最后修改”。只有逐条对照代码/运行结果后才能更新这个日期。
- **核对依据**必须写具体文件或命令，读者能复现。
- 状态只有三种：`现行`、`草案`、`已弃用（见替代文档）`。
- 已弃用文档不留在现行目录，移入 `archive/` 并在归档索引登记。

## 5. 单一事实源映射

同一事实只允许有一个“主文档”，其他位置链接过去。

| 事实 | 主文档 | 代码事实源 |
|---|---|---|
| 主路径与分层 | `guide/architecture.md` | `harness/agent_factory.py`、`api/v1/chat.py` |
| 请求时序 / SSE 事件 | `guide/runtime.md` | `harness/stream_harness.py`、`harness/sse_bridge.py`、`sdk/protocol.ts` |
| HTTP 端点 / 字段 | `api/chat-api.md` | `api/v1/*.py` |
| 鉴权与角色 | `api/introduction.md` | `api/v1/auth.py`、`api/deps.py` |
| SQL 安全 / 审批 | `advanced/security.md` | `agents/security.py`、`harness/sql_gate*.py`、`core/approval_policy.py` |
| 数据库支持范围 | `advanced/database-access.md` | `db/session.py`、`db/dialects/*` |
| 知识库 ACL / 发布 | `knowledge/permissions.md`、`knowledge/openwiki.md` | `knowledge/*`、`api/v1/knowledge_api.py` |
| 前端渲染 / 状态 | `develop/frontend-dev.md` | `frontend-react/src/sdk/*`、`stores/chat.ts` |
| Agent 扩展方式 | `develop/agent-dev.md` | `harness/tools/*`、`middleware/*` |
| Agent 协作约定 | 仓库根 `AGENTS.md` / `CLAUDE.md` | —— |

改代码时按下表检查文档：

| 代码变更 | 必须同步 |
|---|---|
| SSE 事件 / 字段 | `guide/runtime.md`、`api/chat-api.md`、`sdk/protocol.ts` |
| HTTP 路由 / 请求体 | `api/chat-api.md` |
| SQL 闸门 / 审批档位 | `advanced/security.md` |
| 工具签名 / docstring | `develop/agent-dev.md`（工具契约） |
| 模型/上下文默认值 | `guide/runtime.md`、`guide/quick-start.md` |
| 数据库支持范围 | `advanced/database-access.md` |
| 前端目录/关键组件 | `develop/frontend-dev.md` |
| 部署拓扑/卷/端口 | `guide/deployment.md` |

## 6. 生命周期

```text
草案（draft）
  → 现行（current）   代码合并 + 文档核对 + 导航可达
  → 弃用（deprecated） 有替代文档，保留 1 个发布周期
  → 归档（archived）   移入 archive/，登记索引，不再修改
```

### 归档判据

满足任一即应归档：

- 描述的是**已完成/已放弃**的计划、迁移、专项设计；
- 是一次性的测试执行报告、审计报告、对比分析；
- 被新架构取代（如 13 节点工作流被 Harness 主循环取代）；
- 超过 3 个月未核对，且不再是新人的必读材料。

### 归档命名

```text
docs/archive/<类别>/<YYYY-MM-DD>-<slug>.md
```

类别：`plans` / `reference` / `qa` / `handover` / `root`。日期取文档**产生**日期，不是归档日期。归档文件顶部加一行：

```markdown
> **已归档**：<日期> · **原因**：<一句话> · **替代**：<现行文档链接或“无”>
```

> 历史归档文件（2026-11 之前）可以不回填这一行；新归档必须写。

## 7. 评审与维护

| 时机 | 动作 |
|---|---|
| 每个影响契约的 PR | 按 §5 映射表检查；缺文档更新则阻塞合并 |
| 每月 | 抽查 3 篇高频文档，按“核对依据”复跑一次 |
| 每个发布 | 更新 `HANDOVER.md` 的“当前状态”，不写流水账 |
| 架构变更 | 先改 `architecture.md` 与 `runtime.md`，再改代码注释 |

“文档债务”用 Issue 记录，不藏在聊天里。

## 8. 自动化检查

VitePress 构建已启用死链检查（`ignoreDeadLinks` 只放行已知例外）。建议在 CI 增加：

```bash
# 1. 文档站构建（死链 + 语法）
cd docs && npm run docs:build

# 2. 现行文档不得引用归档路径
grep -rn "archive/" docs/guide docs/api docs/advanced docs/develop docs/knowledge

# 3. 现行文档必须有状态头
grep -L "最后核对" docs/guide/*.md docs/api/*.md docs/advanced/*.md docs/develop/*.md
```

第 2 条允许在“历史背景”段落里出现归档链接，但必须是明确的“已归档”语境。

## 9. 本次重构记录（2026-11-12）

### 重写（事实纠偏）

- `guide/architecture.md`：从“8 Agent + 13 节点”改为 Harness 主循环 + 中间件 + 工具。
- `guide/runtime.md`：新增，替代 `guide/workflow.md`（13 节点状态机）。
- `api/introduction.md`：从“尚未接入鉴权”改为真实 JWT / 管理员 / 知识库双通道。
- `advanced/security.md`：从示意代码改为真实的 `classify_sql` / `sql_gate` / `apply_approval`，并标注“脱敏未接线”等缺口。
- `advanced/database-access.md`：明确“运行时不支持 SQL Server/Oracle，只有方言提示”。
- `develop/agent-dev.md`：从 legacy 节点开发改为工具/中间件/Skill/插件扩展。
- `develop/frontend-dev.md`：按当前 `frontend-react/src` 重写（ProcessPanel、DeepThink、TurnNavigator 等）。

### 归档

| 原路径 | 新路径 | 原因 |
|---|---|---|
| `guide/workflow.md` | `archive/reference/2026-06-26-legacy-workflow-13node.md` | 描述已归档的 13 节点图 |
| `NEXT_STEPS.md` | `archive/plans/2026-10-16-next-steps-roadmap.md` | 一次性路线图，多数条目已完成/作废 |
| `plans/*.md`（3 篇） | `archive/plans/` | 已完成的实施计划 |
| `qa/*.md`（4 篇） | `archive/qa/` | 2026-09 的测试报告与专项设计，环境已变（Vue → React） |
| `reference/harness-landing-gap-analysis.md` | `archive/reference/2026-10-10-harness-landing-gap-analysis.md` | 时间点差距分析，结论已被后续交付覆盖 |
| `HANDOVER.md`（49KB 编年史） | `archive/handover/2026-11-02-handover-history.md` | 保留历史；现行交接改为短文档 |

### 导航

- 移除“质量”一级入口（测试报告不再作为对外文档）。
- “理解系统”增加“运行时与流式协议”。
- 归档区只保留索引页参与构建，归档正文不参与站点构建。

## 10. 写作检查清单

- [ ] 标题下有一句话说明“这篇解决什么问题”。
- [ ] 有状态头与核对依据。
- [ ] 每个代码路径/端点都能在仓库里找到。
- [ ] 不复制其他文档的大段内容，改用链接。
- [ ] 示例命令可以直接复制运行（端口、路径、Windows/Linux 差异写清）。
- [ ] 明确“已知缺口”，不把计划写成现状。
- [ ] 归档文档不再修改；需要更新时写新文档并在归档索引标注替代关系。
