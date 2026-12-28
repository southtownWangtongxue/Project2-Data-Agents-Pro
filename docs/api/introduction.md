# API 鉴权与访问控制

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/app/api/v1/auth.py`、`backend/app/api/deps.py`、`backend/app/core/config.py`、`backend/app/api/v1/chat.py`。

## 1. 认证方式

系统使用 **JWT（HS256）**。除登录与健康检查外，所有 `/api/v1/*` 接口都要求：

```http
Authorization: Bearer <access_token>
```

- 签名密钥：`JWT_SECRET`（默认值仅用于本地开发，生产必须覆盖）。
- 有效期：`JWT_EXPIRE_HOURS`，默认 24 小时。
- 缺失 / 过期 / 无效 token 统一返回 `401`。
- 登录失败返回 `401 {"detail": "用户名或密码错误"}`，不区分用户名与密码错误。

## 2. 登录

### `POST /api/v1/auth/login`

```json
{
  "user_name": "admin",
  "password": "12345678"
}
```

响应：

```json
{
  "access_token": "eyJ...",
  "user_name": "admin",
  "nick_name": "管理员",
  "user_type": "00"
}
```

密码以 SHA-256 加盐哈希存储在 `da_sys_user`；登录成功会更新 `login_ip` / `login_date`。

### `GET /api/v1/auth/me`

返回当前 token 对应的用户：

```json
{ "user_name": "admin", "nick_name": "管理员", "user_type": "00" }
```

前端把 token 存在 `localStorage` 的 `token` 键，`api/client.ts` 自动附加 Authorization；收到 `401` 时清理登录态并跳转登录页。

## 3. 角色模型

| 角色 | 判定 | 权限 |
|---|---|---|
| 平台管理员 | `user_type == "00"` | 模型/技能/插件/MCP/审批策略的安装、导入、删除、全局启停；知识库跨空间兜底 |
| 普通用户 | 其他 `user_type` | 对话、查看自己的会话、上传个人文档、修改**自己的**能力启用集 |

管理员校验由 `require_admin` 依赖实现；普通用户写接口返回 `403`。

### 个人级启停

新表 `user_capability_prefs(user_name, kind, item_id, enabled)` 保存个人选择：

- `GET /api/v1/config/preferences`
- `PUT /api/v1/config/preferences`

实际生效链路：**全局启用 ∩ 个人启用 ∩ 本轮显式选择**（`skills` / `mcp_servers` / `agents`）。

## 4. 知识库的双通道鉴权

| 场景 | 凭据 | 说明 |
|---|---|---|
| 用户操作 | `Authorization: Bearer <JWT>` | 按空间角色判定 |
| CI 发布 | `X-Publish-Token: <KNOWLEDGE_PUBLISH_TOKEN>` | 仅发布/归档接口；不使用管理员 JWT |

`KNOWLEDGE_PUBLISH_TOKEN` 为空时，发布接口只接受管理员或空间 `publisher` 的 JWT。CI 使用的 service token 仍需通过 space role 校验。

## 5. 数据源与权限边界

- 数据源列表：`GET /api/v1/datasource/list`，当前返回配置中的 MySQL / PostgreSQL 两个实例。
- 查询执行不接收客户端传入的连接串；模型只能通过 `run_sql` 工具访问后端已配置的库。
- 知识库检索不接收客户端传入的 `space_id` 列表，必须由 `KnowledgePrincipal` 计算可访问空间。

## 6. 生产部署检查

- [ ] 覆盖 `JWT_SECRET`（不要使用默认值）。
- [ ] 覆盖 `KNOWLEDGE_PUBLISH_TOKEN`，并只配置在 CI Secret 中。
- [ ] 修改默认管理员密码。
- [ ] 若横向扩容，先解决 HITL 同进程约束（见 [安全机制](../advanced/security.md)）。
- [ ] 反向代理只暴露 80/443，不直接暴露 8000/3306/6379/19530。
