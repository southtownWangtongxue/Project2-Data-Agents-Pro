# 安全机制与审批流

> **状态**：现行 · **最后核对**：2026-12-28
> **核对依据**：`backend/app/agents/security.py`、`harness/sql_gate.py`、`harness/sql_gate_middleware.py`、`core/approval_policy.py`、`api/v1/approve.py`、`harness/tools/data_tools.py`。
> 本文只描述**代码里真实存在**的控制；未接线的能力会明确标注为缺口。

## 1. 安全原则

**读数据随意，改数据必批。**

只读查询（SELECT / WITH / SHOW / DESCRIBE / EXPLAIN 等）自动执行；写类 SQL（DML / DDL / 权限操作）进入人工审批；无法判定的语句按 `deny` 处理（deny-by-default）。

## 2. 四层防线

```text
① 能力隔离   模型只能通过工具触达数据库，没有隐式连接句柄
② SQL 闸门   classify_sql → approval_policy 档位 → allow / ask / deny
③ 提示词     SOP 要求只读优先、单条 SQL、禁止多语句
④ 审计       审批动作写 approval_records；知识库操作写 kb_audit
```

## 3. SQL 分类（`classify_sql`）

实现：`backend/app/agents/security.py`。不是“正则命中写关键词”的简单判断，而是**只读白名单 + 多语句逐条检查**：

1. 按分号拆分多语句；任一条不命中只读白名单 → `dangerous`。
2. 只读白名单：`SELECT / WITH / SHOW / DESCRIBE / DESC / EXPLAIN / VALUES / TABLE`。
3. 检查只读语句内的写特征（`INTO`、`OUTFILE`、`FOR UPDATE` 等）→ `dangerous`。
4. 含风险信号（如 `SLEEP`、`XP_CMDSHELL`）时调用 LLM 二次确认；**LLM 只能升级为高危，不能降级为安全**。
5. 空语句由 `run_sql` 直接拒绝；分类过程异常或分类结果非法 → `deny`（deny-by-default）。

返回结构：

```json
{
  "category": "safe | dangerous",
  "risk_level": "dml | ddl | admin",
  "method": "whitelist | write-hint | whitelist+llm",
  "reason": "..."
}
```

## 4. 审批档位

`backend/configs/approval_policy.json`，由 `core/approval_policy.py` 读取并热更新：

| 档位 | 自动放行 | 仍需审批 |
|---|---|---|
| `read_only`（默认，最严） | 只读 | 所有 DML / DDL / 权限操作 |
| `workspace_write` | 只读 + DML | DDL / 权限操作 |
| `full_access` | 全部 | 无（切换需 `confirm=true`） |

接口：`GET/PUT /api/v1/approve/policy`。`full_access` 是高危档位，必须二次确认。

## 5. 闸门决策

`harness/sql_gate.py` 是纯函数：

```python
decide_sql_gate(classification, tier) -> "allow" | "ask" | "deny"
```

- 分类结果非法 → `deny`；
- `safe` → `allow`；
- `dangerous` 且风险等级在当前档位自动放行集合 → `allow`；
- 否则 → `ask`。

`SqlGateMiddleware` 只拦截 `run_sql`；其他工具不经过审批。

## 6. 人工审批（HITL）

### 6.1 挂起

```text
run_sql 调用
  → classify_sql
  → decide_sql_gate == "ask"
  → interrupt({type, sql, purpose, reason})
  → SSE approval_required
  → 前端审批卡
```

### 6.2 恢复

`POST /api/v1/approve`：

```json
{ "task_id": "admin:uuid", "action": "approve | reject | edit", "comment": "...", "edited_sql": "" }
```

`apply_approval()` 的语义：

| 决策 | 行为 |
|---|---|
| `approve` | 原 SQL 执行 |
| `edit` | 用 `edited_sql` 替换；重新分类且未风险升级后才执行 |
| `reject` | 返回拒绝原因给模型，SQL 不执行 |
| 畸形 resume 值 | 按拒绝处理，不在安全核心抛异常 |

Schema 层双保险：`approve` / `reject` 携带 `edited_sql` 会被拒绝（422）；`edit` 不带 `edited_sql` 也会被拒绝。因此审批回传通道**无法夹带任意 SQL**。

编辑后的 SQL 在中间件中重新调用 `classify_sql()`：分类异常按拒绝处理；按 `read < dml < ddl < admin` 判断风险升级时，不沿用原审批，模型需以新请求重新走审批。同级或降低风险仍要经过 `run_sql` 的资源护栏。管理员审批不替代表/行/列数据权限（该权限当前尚未接线）。

### 6.3 同进程约束（重要）

`core/hitl.py` 的 waiter 是**进程内内存字典**，不是 Redis：

- ✅ 单 worker（当前 `uvicorn` 默认）正常；
- ❌ 多 worker / 多副本时，审批请求可能落到另一个进程，`resolve()` 返回 False，流程会落到 legacy 兜底分支并超时。

横向扩容前必须改为 Redis pub/sub，或用粘性会话把审批请求路由回原进程。**在此之前不要开启多 worker。**

## 7. 资源护栏

`run_sql` 在审批之外还有硬限制：

| 限制 | 行为 |
|---|---|
| 空 SQL / 超过 200,000 字符 | `success=false` |
| 执行超过 60s | `success=false`，提示缩小范围 |
| 返回超过 200 行 | 只返回前 200 行，`truncated=true` |
| 输出 JSON 超过 1MB | 逐行回退，`truncated=true` |

实现上使用 `fetchmany(MAX_ROWS + 1)`，避免超大结果集一次性读入内存；PostgreSQL 尽力设置 `SET LOCAL statement_timeout = 60000`。返回前会在行副本上调用 `mask_sensitive_data()`，对手机号、身份证号和邮箱模式打码；不修改执行器返回的原始行对象。该按值正则脱敏不是完整的表/行/列权限控制。返回字段保持：

```text
success / sql / row_count / returned_rows / truncated /
columns / rows / duration_ms / error
```

## 8. 审计

| 事件 | 落点 |
|---|---|
| 审批通过 / 驳回 / 越权拒绝 | `approval_records` |
| 知识库发布 / 回滚 / 成员 / 文档 | `kb_audit` |
| SQL 闸门决策 | 服务端日志 `[SqlGate]` |

审批审计写失败只告警，不阻断审批主流程。审批审计中的 `edit` 表示“已受理的修改决策”，是否实际执行以后续工具结果为准。数据库引擎初始化日志不输出连接串；工具流水线、MCP 调用和 `run_sql` 日志中的字符串参数/SQL/错误只记录长度和 SHA-256 短摘要，敏感键名（密码、令牌、密钥、凭证、Cookie、DSN 等）直接替换为 `[redacted]`，工具异常日志只记录异常类型。返回给模型的错误详情不写入上述日志。

## 9. 已知缺口（不要当成已实现）

| 缺口 | 现状 | 影响 |
|---|---|---|
| 数据表/行/列权限未接线 | 查询仍使用全局数据库连接和权限 | 需要服务端身份与 AST/受控视图策略，不能只靠脱敏或审批 |
| 脱敏范围有限 | 当前只按字符串模式识别手机号、身份证和邮箱 | 其他敏感字段需显式规则，且非字符串类型需专门处理 |
| HITL 多进程 | waiter 是进程内字典 | 扩容前必须改造 |
| 写操作实际不可达 | SOP 极强，模型通常拒绝生成写 SQL（历史验证） | 审批卡在真实模型下很少触发；属“过度安全”，不是漏洞 |
| legacy 路径 | `graph/` 仍有独立安全节点 | 只用于 `HARNESS_MODE=off` 回退 |

> 如果产品决定放开写操作，需要调整 SOP，让模型在用户明确要求时生成写 SQL 交给闸门；否则第 2 层审批形同虚设。

## 10. 部署建议

1. 业务库使用**只读账号**；确需写入时单独授权。
2. 数据库只开内网，后端是唯一出口。
3. 生产覆盖 `JWT_SECRET`，修改默认管理员密码。
4. 反向代理只暴露 80/443。
5. 审批档位保持 `read_only`，除非有明确的业务授权流程。
