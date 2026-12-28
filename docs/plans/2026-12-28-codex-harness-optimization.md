# Codex Harness Optimization Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 在不重写 DataAgent Pro 主循环的前提下，分阶段补齐数据权限、持久审批、统一工具治理、双轨上下文、可信插件和受控长期记忆。

**Architecture:** 保留 FastAPI + Deep Agents 0.7.32 + Redis checkpointer + MySQL 事件溯源。新增请求级 Principal、ActionMiddleware、ApprovalService 和 ArtifactStore；旧工具链先 shadow、后迁移，SSE 只增加可选字段。

**Tech Stack:** Python 3.11、FastAPI、Deep Agents/LangGraph、SQLAlchemy async、Redis、MySQL、sqlglot、React 18.3、TypeScript、Ant Design X。

**设计依据:** `docs/plans/2026-12-28-codex-harness-optimization-design.md`。

---

## 全局执行约束

1. 按 Task 1 → 11 顺序实施，不跨阶段打开后续开关。
2. 不修改 `backend/app/graph/` legacy 13 节点逻辑，不重启用户服务。
3. 不覆盖用户已有未跟踪文件；提交只暂存本任务明确列出的文件。
4. 自动验证只做编译、类型和构建检查，不主动运行 pytest/vitest，不为 RED/GREEN 新增测试流程。
5. 每个 Task 的手工验证交给用户执行；涉及流式时必须验证真实 HTTP/SSE/DB，不能以导入成功替代。
6. 现有 SSE 字段不改名、不改义；新增字段均为 optional。`sql` 继续读取 `ev.sql || ev.content`，`usage` 继续扁平。
7. 后端使用 `uv run`，前端构建如遇系统 TEMP 沙箱问题，将 `TEMP/TMP` 指向 `frontend-react/.esbuild-tmp`。

## Task 0: 记录兼容基线

**Files:**
- Read: `docs/HANDOVER.md`
- Read: `docs/guide/architecture.md`
- Read: `docs/guide/runtime.md`
- Read: `backend/configs/patch.json`

**Steps:**

1. 执行 `git status --short`，记录现有改动，不清理用户文件。
2. 记录当前 provider、上下文窗口、审批档位、Harness 开关和工具开关。
3. 用户手动执行一次普通分析，保存完整 SSE 和页面表现作为基线。
4. 用户手动执行一次审批（若写操作不可达，记录该事实，不为了测试放宽 SOP）。
5. 建立一份验收记录，后续每阶段只比较相关指标，不要求旧写路径突然可用。

**Expected baseline:** 普通查询事件序列完整；若基线已失败，先记录为前置问题，不把旧故障算作本方案回归。

## Task 1: P0 安全补缺——编辑重验、脱敏和日志去敏

**Files:**
- Modify: `backend/app/harness/sql_gate_middleware.py:34-112`
- Modify: `backend/app/api/v1/approve.py:83-98`
- Modify: `backend/app/harness/tools/data_tools.py`
- Modify: `backend/app/core/tool_pipeline.py:39-59`
- Modify: `backend/app/mcp_client.py`
- Modify: `backend/app/db/session.py:49-58`
- Modify: `docs/advanced/security.md`

**Steps:**

1. 在 `sql_gate_middleware.py` 增加风险排序辅助函数，保持 `read < dml < ddl < admin`：

```python
_RISK_RANK = {"read": 0, "dml": 1, "ddl": 2, "admin": 3}


def _risk_escalated(before: dict, after: dict) -> bool:
    return _RISK_RANK.get(str(after.get("risk_level")), 3) > _RISK_RANK.get(
        str(before.get("risk_level")), 3
    )
```

2. 在 `new_args.get("sql") != sql` 分支中重新调用 `classify_sql()`；分类异常按拒绝处理，风险升高时不执行，返回“修改后的 SQL 风险已升级，请作为新请求重新审批”。
3. 同级或降低风险仍须通过后续 DataPolicy（Task 2 接入）；不得仅因审批人是管理员而跳过数据权限和资源限制。
4. 更新 `approve.py` 注释，删除“edited_sql 不做安全重分类”的旧契约说明；保留 `ApproveRequest` 对 `edited_sql` 的 schema 双保险。
5. 在 `data_tools.py` 对返回行做复制后脱敏，避免 `mask_sensitive_data()` 原位修改未处理数据：

```python
from copy import deepcopy
from app.agents.security import mask_sensitive_data

returned = mask_sensitive_data(deepcopy(rows[:MAX_ROWS]))
```

6. 保留 `row_count` 的真实观察值；`truncated`、200 行、1MB、60s 和 200,000 字符口径不变。
7. 在 `db/session.py` 删除 `log.info(database_url)`，改为仅记录 `DB_TYPE` 和数据库名，不记录用户名、密码或完整 host 凭据。
8. 在 `tool_pipeline.py` 增加共享参数摘要函数：敏感键值直接替换为 `[redacted]`，所有字符串仅记录长度与 SHA-256 短摘要；`run_sql` 和 MCP 内部日志复用或遵循同一口径，异常日志只记异常类型。
9. 更新安全文档，明确“管理员审批不替代数据权限，修改参数必须重新验证”。

**Compile check:**

```bash
cd backend
uv run python -m compileall -q app
```

Expected: exit code 0，无语法错误。

**Manual verification:**

- 原 SQL 为 DML，编辑为 DROP/权限操作时不得直接执行。
- 编辑为同风险 SQL 时，会话轨迹保留原 SQL，审批审计记录提交的修改 SQL，最终以工具结果确认实际执行。
- 查询手机号、身份证、邮箱时，表格、模型工具结果和导出前数据均按规则脱敏。
- 触发 SQL 执行失败、短 `purpose` 或带密码/token 的 MCP 调用后，日志中仍不得出现完整 SQL、连接密码或敏感参数。
- 普通只读查询结果行数、截断和 SSE 字段保持原口径。

**Commit:**

```bash
git add backend/app/harness/sql_gate_middleware.py backend/app/api/v1/approve.py backend/app/harness/tools/data_tools.py backend/app/core/tool_pipeline.py backend/app/mcp_client.py backend/app/db/session.py docs/advanced/security.md docs/plans/2026-12-28-codex-harness-optimization.md
git commit -m "fix(security): revalidate edited SQL and mask tool data"
```

## Task 2: P1 数据身份与表/列权限

**Files:**
- Create: `backend/app/core/data_principal.py`
- Create: `backend/app/core/data_policy.py`
- Create: `backend/app/db/sql_policy.py`
- Create: `backend/configs/data_policy.example.json`
- Modify: `backend/pyproject.toml`
- Modify: `backend/uv.lock`
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/harness/stream_harness.py:209-264`
- Modify: `backend/app/harness/tools/data_tools.py`
- Modify: `backend/app/harness/sql_gate_middleware.py`
- Modify: `backend/app/api/v1/datasource.py`
- Modify: `docs/advanced/database-access.md`
- Modify: `docs/advanced/security.md`

**Steps:**

1. 添加 SQL AST 依赖并更新锁文件：

```bash
cd backend
uv add sqlglot
```

2. 在 `config.py` 增加 `DATA_POLICY_ENABLED: bool = False`、`DATA_POLICY_STRICT: bool = False` 和 `RESULT_MASKING_ENABLED: bool = True`。
3. 仿照 `knowledge/principal.py` 实现 ContextVar，提供 `set_data_principal()`、`get_data_principal()`、`clear_data_principal()`；在 `stream_chat_harness` 设置并在 `finally` 清理。
4. 定义示例配置，默认不启用；启用且 strict 时缺规则即拒绝：

```json
{
  "version": 1,
  "default": "deny",
  "roles": {
    "admin": {
      "datasources": ["mysql", "postgresql"],
      "tables": ["*"],
      "deny_columns": [],
      "mask_columns": {}
    },
    "viewer": {
      "datasources": ["mysql"],
      "tables": ["public_sales_view"],
      "deny_columns": ["public_sales_view.internal_cost"],
      "mask_columns": {"public_sales_view.customer_phone": "phone"}
    }
  },
  "user_roles": {"admin": ["admin"]}
}
```

5. `sql_policy.py` 使用 `sqlglot.parse()` 按当前方言解析；多条语句、解析失败、未知表、被拒绝列和未支持写语法在 strict 下全部 deny-by-default。
6. 首版只实现语句、表、列校验。需要行级隔离的表只能暴露经管理员审核的视图；不得把配置中的过滤字符串直接拼进 SQL。
7. `get_table_schema` 在语义筛选之后、DDL 返回之前过滤无权限表；`run_sql` 独立再次调用 `authorize_sql()`。
8. 审批编辑后的 SQL 也调用同一 `authorize_sql()`；任何权限失败都不进入执行器。
9. `/datasource/list` 只返回当前 Principal 可用的数据源，并避免向普通用户暴露非必要 host 信息。
10. 文档明确：MySQL 行级权限通过受控视图，PostgreSQL 后续可接 RLS；数据库账号仍需最小权限。

**Compile check:** 同 Task 1。

**Manual verification:**

- 开关关闭时行为与基线一致。
- strict 开启后，viewer 无法查看未授权表 DDL，直接写 SQL 也被拒绝。
- 通过子查询、CTE、别名或 `SELECT *` 访问拒绝列时必须拒绝或按明确规则处理，不得绕过。
- viewer 可查询授权视图，但不能查询其底层受限表。
- 普通用户看不到未授权数据源；artifact/导出在 Task 6 接入同样规则。

**Commit:**

```bash
git add backend/app/core/data_principal.py backend/app/core/data_policy.py backend/app/db/sql_policy.py backend/configs/data_policy.example.json backend/pyproject.toml backend/uv.lock backend/app/core/config.py backend/app/harness/stream_harness.py backend/app/harness/tools/data_tools.py backend/app/harness/sql_gate_middleware.py backend/app/api/v1/datasource.py docs/advanced/database-access.md docs/advanced/security.md
git commit -m "feat(security): add request-scoped data access policies"
```

## Task 3: P2 持久审批请求与多 worker 通知

**Files:**
- Create: `backend/app/models/approval_request.py`
- Create: `backend/app/harness/approval_service.py`
- Create: `backend/app/harness/resume_service.py`
- Modify: `backend/app/models/__init__.py:17-33`
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/core/hitl.py`
- Modify: `backend/app/harness/sql_gate_middleware.py`
- Modify: `backend/app/harness/stream_harness.py`
- Modify: `backend/app/api/v1/approve.py`
- Modify: `docs/api/chat-api.md`
- Modify: `docs/advanced/security.md`

**Steps:**

1. 增加 `DURABLE_HITL_ENABLED=false`、`APPROVAL_TIMEOUT_SECONDS=300`、`HITL_REDIS_PREFIX=dataagent:hitl`。
2. 新建 `approval_requests`，字段至少包括：

```text
id VARCHAR(36) PK
thread_id VARCHAR(128), run_id VARCHAR(128), turn_index INT NULL
action_id VARCHAR(36) UNIQUE, tool_call_id VARCHAR(128), tool_name VARCHAR(128)
owner_user VARCHAR(30), args_json MEDIUMTEXT, args_sha256 CHAR(64)
risk_level VARCHAR(16), policy_version VARCHAR(64)
status VARCHAR(16), decision_json TEXT NULL, expires_at DATETIME
created_at DATETIME, decided_at DATETIME NULL, resumed_at DATETIME NULL
INDEX(thread_id, status), INDEX(owner_user, status), INDEX(expires_at)
```

3. 在 `models/__init__.py` 注册新模型，利用现有 `create_all` 创建新表；不修改旧 `approval_records` 表结构。
4. `ApprovalService.create_pending()` 必须在 LangGraph `interrupt()` 前完成持久化；入库失败时 ask 动作失败关闭。
5. `decide()` 使用 `UPDATE ... WHERE id=? AND status='pending'` 原子消费；影响行数为 0 时返回 409，不重复通知或恢复。
6. `approve` 必须匹配当前参数摘要；`edit` 重新执行 Task 1/2 校验，并将最终参数摘要写入决策。
7. `core/hitl.py` 保留本地 Future 作为活跃流优化，增加 Redis pub/sub 通知。收到通知后从数据库读取最终决策，不能直接信任 pub/sub  payload。
8. 非管理员继续 403；发起人、审批人和决策写入现有 `approval_records`，审计失败不得改变已提交状态。
9. 增加 `GET /approve/pending`、`GET /approve/requests/{request_id}`；普通用户只能看自己的请求，管理员可审批。
10. 旧 `POST /approve` 的 `task_id/action/edited_sql` 保留；新增可选 `approval_id`，新客户端优先使用。
11. durable 模式开启而 Redis checkpointer 不可用，需要审批的动作失败关闭；普通只读查询不受影响。

**Compile check:** 同 Task 1。

**Manual verification:**

- 两个 worker 下，审批请求落到任一 worker 都能正确决策，活跃 SSE 只恢复一次。
- 同一审批连续点击两次，一次成功，另一次返回 409；数据库只有一条有效状态迁移。
- 非管理员、过期请求、参数摘要不匹配均被拒绝。
- Redis 通知丢失时，可通过数据库轮询发现最终状态。
- 原 `task_id` 调用方式继续可用。

**Commit:**

```bash
git add backend/app/models/approval_request.py backend/app/harness/approval_service.py backend/app/harness/resume_service.py backend/app/models/__init__.py backend/app/core/config.py backend/app/core/hitl.py backend/app/harness/sql_gate_middleware.py backend/app/harness/stream_harness.py backend/app/api/v1/approve.py docs/api/chat-api.md docs/advanced/security.md
git commit -m "feat(hitl): persist approval requests and coordinate workers"
```

## Task 4: P2 断线恢复、历史投影与前端审批状态

**Files:**
- Modify: `backend/app/harness/resume_service.py`
- Modify: `backend/app/harness/stream_harness.py`
- Modify: `backend/app/core/event_sourcing.py`
- Modify: `backend/app/core/stream_protocol.py`
- Modify: `frontend-react/src/sdk/protocol.ts`
- Modify: `frontend-react/src/sdk/reducer.ts`
- Modify: `frontend-react/src/sdk/history.ts`
- Modify: `frontend-react/src/sdk/approval.ts`
- Modify: `frontend-react/src/stores/chat.ts`
- Modify: `frontend-react/src/components/chat/ApprovalCard.tsx`
- Modify: `docs/guide/runtime.md`

**Steps:**

1. 无活跃 waiter 时，`resume_service` 使用请求中的 `run_id` 和相同 `Command(resume=...)` 恢复 `build_harness_agent()`，不得调用 legacy `get_graph()` 代替 Harness。
2. 恢复任务将最终 SQL/result/chart/analysis/error 写入现有 `session_events`；首期不要求原 SSE 重连后继续逐 token 输出。
3. checkpointer 状态不存在或已过期时，将请求标记 `failed`，错误码为 `checkpoint_expired`，不得返回假成功。
4. 恢复前按 `action_id` 查询执行记录；已成功执行的副作用工具不得再次执行。
5. 在事件溯源中新增 `APPROVAL` 事件及投影，保存审批 ID、工具名、状态、原因、过期时间和最终参数；不保存未脱敏敏感参数。
6. SSE `approval_required` 增加可选字段：

```typescript
approval_id?: string
action_id?: string
tool_name?: string
tool_call_id?: string
expires_at?: string
```

7. `Msg['approval']` 增加对应可选字段及 `expired/cancelled/failed` 展示状态；旧 `pending/approved/rejected/edited` 语义不变。
8. `resolveApprovalMsg` 有 `approval_id` 时优先发送，否则回退 `task_id`；409 时重新拉取请求状态，不重复提交。
9. 审批完成后若原流已断开，前端轮询请求状态；完成后刷新会话历史，并停止生成中的误导性状态。
10. `ApprovalCard` 根据 `tool_name` 显示通用动作；只有 SQL 工具显示 SQL 编辑器。

**Compile/build checks:**

```bash
cd backend
uv run python -m compileall -q app
cd ../frontend-react
npx tsc -b --pretty false
npm run build
```

Expected: 全部 exit code 0。

**Manual verification:**

- 审批卡出现后关闭页面，再从历史会话进入，可看到同一 pending 请求。
- 断线后审批，后台恢复完成，刷新历史可见最终结果。
- 后端进程重启后，只要 Redis checkpoint 未过期，仍可恢复；checkpoint 过期有明确失败状态。
- 非 SQL 审批不显示 SQL 编辑框；旧历史审批卡仍可展示。

**Commit:**

```bash
git add backend/app/harness/resume_service.py backend/app/harness/stream_harness.py backend/app/core/event_sourcing.py backend/app/core/stream_protocol.py frontend-react/src/sdk/protocol.ts frontend-react/src/sdk/reducer.ts frontend-react/src/sdk/history.ts frontend-react/src/sdk/approval.ts frontend-react/src/stores/chat.ts frontend-react/src/components/chat/ApprovalCard.tsx docs/guide/runtime.md
git commit -m "feat(hitl): restore approvals across disconnected sessions"
```

## Task 5: P3 统一 Action Runtime（先 shadow 后迁移）

**Files:**
- Create: `backend/app/harness/action_runtime.py`
- Create: `backend/app/harness/action_middleware.py`
- Modify: `backend/app/harness/agent_factory.py:267-438`
- Modify: `backend/app/core/tool_pipeline.py`
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/harness/sse_bridge.py`
- Modify: `docs/develop/agent-dev.md`

**Steps:**

1. 增加 `ACTION_RUNTIME_ENABLED=false`、`ACTION_RUNTIME_SHADOW=true`。
2. 定义最小契约，不把 FastAPI Request 或数据库 Session 暴露给模型：

```python
@dataclass(frozen=True)
class ActionCall:
    action_id: str
    thread_id: str
    run_id: str
    tool_call_id: str
    tool_name: str
    args: dict[str, Any]
    args_sha256: str
    source: str


@dataclass(frozen=True)
class PolicyDecision:
    effect: Literal["allow", "ask", "deny"]
    reason: str
    risk_level: str = "read"
    policy_version: str = "v1"
```

3. `ActionMiddleware.awrap_tool_call()` 依次执行：创建 ActionCall → pre hooks → policy → 旧 handler → post hooks → 结构化审计。
4. shadow 模式只记录新策略与旧行为差异，不改变放行结果；Agent spec/fingerprint 增加 action runtime 配置。
5. 迁移顺序固定为：`run_sql` → `write_file/edit_file` → 有副作用 MCP → 导出。只读知识和图表工具继续使用现有流水线，避免一次性迁移。
6. 已迁移工具停用旧 wrapper 中重复的超时和截断，未迁移工具保持原行为。
7. 错误输出至少区分 `business_error / infra_error / permission_denied / approval_rejected / timeout / cancelled`；前端仍可从现有 `tool_result` 读取文本。
8. SQL 安全逻辑封装为策略提供器，稳定一个验收周期后才移除独立 `SqlGateMiddleware`。
9. 更新工具开发文档：新工具必须声明风险、超时、并行性、输出策略和审批规则。

**Compile check:** 后端编译。

**Manual verification:**

- shadow 开关下响应和旧路径一致，只新增审计日志。
- 每个迁移工具的 allow/ask/deny、超时、取消和错误类型符合声明。
- 同一工具不会被旧 wrapper 和 ActionMiddleware 重复截断或重复执行。
- MCP 写操作能够触发审批，只读 MCP 不被误拦截。

**Commit:**

```bash
git add backend/app/harness/action_runtime.py backend/app/harness/action_middleware.py backend/app/harness/agent_factory.py backend/app/core/tool_pipeline.py backend/app/core/config.py backend/app/harness/sse_bridge.py docs/develop/agent-dev.md
git commit -m "feat(harness): add policy-driven action runtime"
```

## Task 6: P4 授权结果 Artifact 与上下文保真

**Files:**
- Create: `backend/app/models/result_artifact.py`
- Create: `backend/app/harness/artifact_store.py`
- Modify: `backend/app/models/__init__.py`
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/harness/tools/data_tools.py`
- Modify: `backend/app/core/tool_pipeline.py`
- Modify: `backend/app/harness/context_budget.py`
- Modify: `backend/app/harness/middleware/context_compression.py`
- Modify: `backend/app/core/usage_metrics.py`
- Modify: `backend/app/api/v1/files.py`
- Modify: `backend/app/core/event_sourcing.py`
- Modify: `frontend-react/src/sdk/protocol.ts`
- Modify: `docs/guide/runtime.md`

**Steps:**

1. 增加 `RESULT_ARTIFACTS_ENABLED=false`、`ARTIFACT_MODEL_PREVIEW_ROWS=20`、`ARTIFACT_TTL_HOURS=24`。
2. `result_artifacts` 保存 `id/owner_user/thread_id/action_id/content_json/content_sha256/row_count/created_at/expires_at`，并建立所有者、会话和过期索引。
3. 只保存经过 DataPolicy 和脱敏后的结果；不创建未脱敏副本。现有 200 行和 1MB 上限保持不变。
4. 工具返回增加 `artifact_id`、字段、总行数、预览行和截断信息；模型 docstring 同步说明可通过受控读取获取结果，禁止虚构未返回行。
5. 下载/读取接口重新检查所有者或管理员权限，并校验数据源权限是否仍有效；不能只凭 UUID 读取。
6. 事件日志存 artifact 引用和摘要，避免重复写入大 JSON；旧 `result` 投影没有 artifact 时继续按原数据展示。
7. 工具裁剪保留 `artifact_id`、SQL、列、行数、错误码和关键汇总，再裁剪大预览；继续复用 ToolMessage ID。
8. 摘要切点必须保证 AIMessage 工具调用与 ToolMessage 成对；不得只保留一边。
9. 将用户问题、授权表结构、SQL、列、关键汇总和审批结论标为优先保留事实。
10. 每次真实 usage 返回后更新估算校准值；估算只用于上下文预算，不用于计费。

**Compile/build checks:** 后端编译、前端 TypeScript 和构建。

**Manual verification:**

- 大结果模型预览不超过限制，artifact 内容与页面表格一致且已脱敏。
- 其他用户获得 artifact UUID 后仍返回 403/404。
- 70% 裁剪和 `/compact` 后，历史没有孤立 ToolMessage，关键 SQL/汇总仍可追溯。
- 旧会话无 artifact 时正常加载，真实 usage 展示字段保持扁平兼容。

**Commit:**

```bash
git add backend/app/models/result_artifact.py backend/app/harness/artifact_store.py backend/app/models/__init__.py backend/app/core/config.py backend/app/harness/tools/data_tools.py backend/app/core/tool_pipeline.py backend/app/harness/context_budget.py backend/app/harness/middleware/context_compression.py backend/app/core/usage_metrics.py backend/app/api/v1/files.py backend/app/core/event_sourcing.py frontend-react/src/sdk/protocol.ts docs/guide/runtime.md
git commit -m "feat(context): preserve authorized results as artifacts"
```

## Task 7: 验证闭环与质量度量

**Files:**
- Modify: `backend/app/harness/agent_factory.py:34-64`
- Modify: `backend/app/harness/action_runtime.py`
- Modify: `backend/app/core/usage_metrics.py`
- Modify: `backend/app/harness/stream_harness.py`
- Create: `docs/advanced/harness-acceptance.md`

**Steps:**

1. 不增加固定图节点；在现有 SOP 中保留“最多换 2 种写法、连续失败明确告知”的预算。
2. 对结构化 `business_error` 要求模型先阅读错误再修正；权限/审批错误不得反复重试。
3. Provider 重试前查询 Action 执行状态，副作用已开始的请求不得整段盲目重放。
4. 在日志和 usage 附加 Action 统计：工具数、重试数、业务修正数、审批等待、压缩次数和 artifact 数；不改变现有 usage 字段。
5. 在验收文档建立固定问题集：简单查询、多表统计、无数据、SQL 错误修正、知识引用、报告、大结果、长会话和越权访问。
6. 每阶段由用户记录成功率、耗时、Token、无效工具调用和证据完整情况，与 Task 0 基线比较。

**Compile check:** 后端编译。

**Manual verification:** 按 `harness-acceptance.md` 执行完整问题集；重复副作用数必须为 0，越权访问必须全部被拦截。

**Commit:**

```bash
git add backend/app/harness/agent_factory.py backend/app/harness/action_runtime.py backend/app/core/usage_metrics.py backend/app/harness/stream_harness.py docs/advanced/harness-acceptance.md
git commit -m "feat(harness): add verified tool feedback metrics"
```

## Task 8: P5 插件 Hook 接线、信任和安全执行

**Files:**
- Create: `backend/app/core/plugin_trust.py`
- Create: `backend/app/core/plugin_hooks.py`
- Modify: `backend/app/core/plugins.py`
- Modify: `backend/app/harness/action_middleware.py`
- Modify: `backend/app/harness/middleware/context_compression.py`
- Modify: `backend/app/harness/stream_harness.py`
- Modify: `backend/app/api/v1/plugins.py`
- Modify: `backend/app/core/config.py`
- Modify: `frontend-react/src/pages/admin/PluginConfig.tsx`
- Modify: `docs/develop/agent-dev.md`

**Steps:**

1. 增加 `PLUGIN_HOOKS_V2_ENABLED=false`；关闭时保持现状。
2. 计算插件清单、Hook 配置和脚本文件的 SHA-256，信任绑定整个内容集合；任何变化都转为 `modified/untrusted` 并跳过。
3. 新 Hook 命令格式使用 `argv: list[str]`，`subprocess.run(argv, shell=False, cwd=plugin_root, env=allowed_env, timeout=...)`；旧 `command` 字符串默认不执行。
4. 将 Hook 接到 `PreToolUse/PostToolUse/PreCompact/PostCompact/SessionEnd`；只有同步 PreToolUse 可以阻断，异步 Hook 不可审批或改写。
5. Hook 输出限制、超时和异常策略保持明确：审计 Hook 失败不阻断；安全策略 Hook 失败关闭。
6. 管理 API 提供查看差异、信任当前版本和禁用 Hook；信任操作仅管理员，并写审计。
7. 版本更新前保留上一版本内容寻址备份；回滚只切换版本指针，不删除审计。
8. 管理页面显示版本、信任状态、修改提示和最近执行结果，不新增图标库或亮色主题。

**Compile/build checks:** 后端编译、前端 TypeScript 和构建。

**Manual verification:**

- PreToolUse 能阻止测试工具，PostToolUse 能记录结果，异步 Hook 不能阻断。
- 修改任意脚本后 Hook 自动停用，重新信任后恢复。
- 字符串 Shell 注入参数不会被解释执行；超时和环境变量白名单有效。
- 未信任、失败和回滚版本都有明确页面状态。

**Commit:**

```bash
git add backend/app/core/plugin_trust.py backend/app/core/plugin_hooks.py backend/app/core/plugins.py backend/app/harness/action_middleware.py backend/app/harness/middleware/context_compression.py backend/app/harness/stream_harness.py backend/app/api/v1/plugins.py backend/app/core/config.py frontend-react/src/pages/admin/PluginConfig.tsx docs/develop/agent-dev.md
git commit -m "feat(plugins): add trusted lifecycle hooks"
```

## Task 9: 子代理最小权限与完整委派输入

**Files:**
- Modify: `backend/app/harness/agent_factory.py:185-212`
- Modify: `backend/app/core/plugins.py:76-117`
- Modify: `backend/app/harness/action_middleware.py`
- Modify: `docs/develop/agent-dev.md`

**Steps:**

1. 校验插件 agent frontmatter 中的 `tools` 只允许已注册名称；未声明工具时不隐式给予全部主 Agent 工具。
2. 构造 `SubAgent` 时按白名单传入工具，显式传入其 Skills；不得依赖自定义子代理自动继承。
3. 默认拒绝 `run_sql` 写操作、权限配置、插件管理和 Hook 信任工具；如需写能力必须单独配置并经过 ActionPolicy。
4. ActionCall 增加可选 `parent_action_id/subagent_name`，用于审计和取消传播。
5. 委派提示词要求一次提供完整任务、输入路径和预期输出，不依赖子代理记住上一次调用。
6. 用中间件限制子代理调用深度和墙钟；若当前 Deep Agents 不支持单个子代理独立预算，不伪造配置项，统一在 task 工具包装层实施。

**Compile check:** 后端编译。

**Manual verification:** 子代理无法调用未声明工具；取消主任务会取消子任务；审计能关联父子 Action；现有 `@Agent` 选择行为不变。

**Commit:**

```bash
git add backend/app/harness/agent_factory.py backend/app/core/plugins.py backend/app/harness/action_middleware.py docs/develop/agent-dev.md
git commit -m "feat(agents): enforce least-privilege delegation"
```

## Task 10: P6 显式、可删除的长期记忆

**Files:**
- Create: `backend/app/models/memory_item.py`
- Create: `backend/app/core/memory_service.py`
- Create: `backend/app/api/v1/memory_api.py`
- Modify: `backend/app/models/__init__.py`
- Modify: `backend/app/api/v1/__init__.py`
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/harness/stream_harness.py`
- Modify: `docs/guide/architecture.md`
- Modify: `docs/api/introduction.md`

**Steps:**

1. 增加 `LONG_TERM_MEMORY_ENABLED=false`、`MEMORY_INJECTION_MAX_CHARS=1200`；默认关闭。
2. `memory_items` 字段包含 `id/scope/owner_user/team_id/key/value/source_thread_id/status/created_at/last_used_at/deleted_at`，scope 仅允许 `personal/team`。
3. 第一期只提供显式 API：用户保存自己的偏好；团队编辑角色维护确认的指标口径。不开放模型任意写记忆工具。
4. 读取和注入前按 Principal 过滤；团队空间沿用知识库角色，不能另建平行权限体系。
5. 每轮只注入与当前用户/团队匹配、未删除且状态有效的少量记忆，超出字符上限时停止，不影响主流程。
6. 删除使用软删除并立即从后续上下文消失；用户可查看来源会话。
7. 明确禁止保存业务行数据、完整查询结果、凭据和审批敏感参数。
8. 不扩建旧 `memory_layer.py`，不自动从所有会话抽取，不新增向量数据库；后续确有需要再单独设计异步提取与整理。

**Compile check:** 后端编译。

**Manual verification:**

- 开关关闭时零记忆读取、零注入。
- 用户 A 的记忆不会出现在用户 B 会话；无团队权限者不能读写团队记忆。
- 删除后新会话不再出现；注入超过上限时安全截断。
- 业务行数据和敏感字段无法通过 API 校验或明确策略进入记忆。

**Commit:**

```bash
git add backend/app/models/memory_item.py backend/app/core/memory_service.py backend/app/api/v1/memory_api.py backend/app/models/__init__.py backend/app/api/v1/__init__.py backend/app/core/config.py backend/app/harness/stream_harness.py docs/guide/architecture.md docs/api/introduction.md
git commit -m "feat(memory): add scoped explicit long-term memories"
```

## Task 11: 文档、灰度与最终手工验收

**Files:**
- Modify: `docs/HANDOVER.md`
- Modify: `docs/guide/architecture.md`
- Modify: `docs/guide/runtime.md`
- Modify: `docs/advanced/security.md`
- Modify: `docs/api/chat-api.md`
- Modify: `docs/advanced/harness-acceptance.md`
- Modify: `AGENTS.md`（仅在默认架构或硬约束实际变化时）

**Steps:**

1. 更新真实生效路径、开关、审批恢复和 artifact 口径；不把未启用功能写成默认能力。
2. 记录新增表和字段的实际用途，不用版本代号代替具体变更。
3. 按 P0 → P6 逐项灰度；每个阶段先单 worker，再双 worker，最后才开启下一项。
4. 回滚顺序为记忆 → 插件 → artifact → Action runtime → durable HITL → DataPolicy；保留新增表和审计。
5. 执行最终编译检查：

```bash
cd backend
uv run python -m compileall -q app
cd ../frontend-react
npx tsc -b --pretty false
npm run build
```

6. 用户按下列清单手工验收并记录结果：

| 场景 | 步骤 | 预期 |
|---|---|---|
| 普通分析 | 发起单表查询 | 完整 SSE、表格与结论正常，usage/done 收尾 |
| 多步分析 | 多表统计并生成图表 | 无重复工具执行，证据引用正确 |
| 无权限表/列 | 直接查询、CTE、别名、DDL 探测 | 全部拒绝且有审计 |
| 脱敏 | 查询手机号/身份证/邮箱 | 模型、页面、artifact、导出一致脱敏 |
| 审批决策 | 通过、拒绝、编辑、风险升级 | 状态正确，编辑重验，升级不直接执行 |
| 审批并发 | 双 worker、重复提交 | 只恢复一次，第二次 409 |
| 断线恢复 | 关闭页面后审批并刷新 | 后台恢复，历史出现最终结果 |
| 重启恢复 | 重启后端后审批 | checkpoint 有效则恢复，过期则明确失败 |
| 大结果压缩 | 触发 70%/85% 和 `/compact` | 无孤立工具消息，artifact 和关键事实完整 |
| 取消与超时 | 长查询、长工具、长报告 | 底层执行停止，无悬挂流和重复副作用 |
| MCP 写操作 | 选择有副作用 MCP | 进入统一审批，只读 MCP 不受影响 |
| 插件信任 | Hook 阻断、超时、改脚本、回滚 | 策略正确，修改后重新信任 |
| 子代理隔离 | 委派检索并尝试越权工具 | 工具白名单和取消传播有效 |
| 记忆隔离 | 个人/团队保存、读取、删除 | 无跨用户泄露，关闭后零注入 |

7. 只有全部安全用例通过且普通 SSE 无回归，才考虑删除旧兼容分支；本计划不强制删除。

**Final commit:**

```bash
git add docs/HANDOVER.md docs/guide/architecture.md docs/guide/runtime.md docs/advanced/security.md docs/api/chat-api.md docs/advanced/harness-acceptance.md AGENTS.md
git commit -m "docs: document phased harness governance rollout"
```

## 完成标准

- 默认配置下旧行为兼容；各阶段可独立关闭。
- 数据权限覆盖 schema、SQL、结果、导出和 artifact，不依赖提示词。
- 审批请求可持久查询、原子消费、多 worker 通知，并在 checkpoint 有效时断线恢复。
- 写操作重复副作用为 0；编辑后的 SQL 不绕过重新验证。
- 上下文裁剪不破坏工具调用配对和关键证据。
- 插件与子代理无隐式权限扩张，长期记忆无跨用户泄露。
- 编译和前端构建通过，真实链路由用户按手工用例验收。
