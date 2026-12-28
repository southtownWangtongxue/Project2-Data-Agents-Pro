# 数据库接入与方言扩展

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/app/db/session.py`、`backend/app/db/dialects/*`、`backend/app/api/v1/datasource.py`、`backend/app/harness/tools/data_tools.py`。
> 本文区分两件事：**能连什么**（运行时）与**有什么方言提示**（SQL 生成）。

## 1. 当前真实支持范围

| 能力 | MySQL | PostgreSQL | SQL Server | Oracle |
|---|---|---|---|---|
| 运行时连接 | ✅ `asyncmy` | ✅ `asyncpg` | ❌ 未接线 | ❌ 未接线 |
| 方言提示配置 | ✅ | ✅ | ✅（仅提示文本） | ✅（仅提示文本） |
| `datasource/list` 返回 | ✅ | ✅ | ❌ | ❌ |

`app/db/dialects/` 里四个文件都有 `llm_prompt_notes`，但 `db/session.py` 只实现了 MySQL 与 PostgreSQL 的连接构造。**不要因为看到 `sqlserver.py` / `oracle.py` 就认为已经支持这两种数据库。**

切换后端：

```ini
# .env
DB_TYPE=mysql          # 或 postgresql
MYSQL_HOST=...
POSTGRES_HOST=...
```

`get_engine()` 根据 `DB_TYPE` 选择连接；`storage` seam 也注册了这两个 provider。

## 2. 数据源列表

```http
GET /api/v1/datasource/list
```

返回配置中的两个实例（不返回密码）：

```json
{
  "total": 2,
  "datasources": [
    { "id": "mysql", "name": "MySQL 业务库", "type": "mysql",
      "host": "localhost", "port": 3306, "database": "business_db", "status": "available" },
    { "id": "postgresql", "name": "PostgreSQL 业务库", "type": "postgresql",
      "host": "localhost", "port": 5432, "database": "business_db", "status": "available" }
  ]
}
```

当前版本没有“多数据源注册中心”：列表是配置的投影，查询始终走 `DB_TYPE` 选中的那个库。要接第二个库，需要扩展 `db/session.py` 与工具层，而不是只加环境变量。

## 3. 接入新数据库（同方言）

如果只是把 MySQL 换一个实例：

1. 修改 `.env` 的 `MYSQL_*`（或 `POSTGRES_*`）；
2. 确保 `DB_TYPE` 对应；
3. 重启后端（引擎是懒加载单例，连接参数变更不会热更新）；
4. 用真实问题验证 `get_table_schema → run_sql`。

## 4. 新增一种方言（如 ClickHouse）

需要改四处，缺一不可：

### 4.1 方言配置

```python
# backend/app/db/dialects/clickhouse.py
CLICKHOUSE_DIALECT_CONFIG = {
    "name": "clickhouse",
    "db_type": "clickhouse",
    "driver": "asynch",
    "connection_template": "clickhouse+asynch://{user}:{password}@{host}:{port}/{database}",
    "llm_prompt_notes": [
        "使用 ClickHouse SQL 语法",
        "日期函数使用 toDate()/toStartOfMonth()",
        "近似去重使用 uniqExact()",
        "不支持事务，避免 UPDATE/DELETE",
    ],
}
```

并在 `dialects/__init__.py` 的 `DIALECT_MAP` 注册。

### 4.2 连接构造

`db/session.py` 增加：

```python
def _clickhouse_url() -> str:
    return (f"clickhouse+asynch://{settings.CLICKHOUSE_USER}:{settings.CLICKHOUSE_PASSWORD}"
            f"@{settings.CLICKHOUSE_HOST}:{settings.CLICKHOUSE_PORT}/{settings.CLICKHOUSE_DATABASE}")

def _build_database_url() -> str:
    if settings.DB_TYPE == "clickhouse":
        return _clickhouse_url()
    ...
```

同时把新 provider 注册进 `storage` seam（`_register_storage_seam()`）。

### 4.3 SQL 执行适配

`agents/sql_coder.execute_sql()` 目前有两处方言相关逻辑：

- PostgreSQL 的 `SET LOCAL statement_timeout`；
- 行数限制使用 `fetchmany`。

新方言若有不同的超时/分页语法，在这里加分支；**不要改 `run_sql` 的返回契约**。

### 4.4 提示词与验证

- `data_tools.get_table_schema()` 通过 SQLAlchemy inspector 读取元数据，通常无需改；
- `generate_sql(..., dialect=...)` 会使用方言名拼提示；
- 用真实库验证：表结构读取、SELECT、超时、行截断、写操作审批。

## 5. 安全边界

- 业务库建议使用**只读账号**；
- 数据库只开内网，后端是唯一出口；
- 客户端不能传连接串或 `datasource_id` 指定任意库；
- 新增方言时不要绕过 `SqlGateMiddleware`——它只认 `run_sql`，新执行工具必须显式接入闸门。

## 6. 常见问题

| 现象 | 排查 |
|---|---|
| 启动后连不上库 | `DB_TYPE` 与对应 `*_HOST` 是否一致；容器内要用服务名 |
| 表结构为空 | 账号是否有 `information_schema` 读取权限 |
| SQL 方言报错 | 检查 `dialects/<name>.py` 的 `llm_prompt_notes` 是否被实际使用 |
| 切库后仍连旧库 | 引擎是进程内单例，改 `.env` 后必须重启 |
| 写操作直接被拒 | 当前档位 `read_only`，或 SOP 阻止了写 SQL（见安全文档） |
