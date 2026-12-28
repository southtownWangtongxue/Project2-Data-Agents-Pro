# Agent 开发指南（Harness 主路径）

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/app/harness/agent_factory.py`、`tools/data_tools.py`、`sql_gate*.py`、`middleware/context_compression.py`、`core/tool_pipeline.py`、`core/plugins.py`。
> 本文只讲当前主路径。`backend/app/graph/` 的节点式 Agent 已归档，新增能力不要写进 `graph/`。

## 1. 心智模型

当前不是「多个 Agent 通过固定节点协作」，而是：

```text
一个主 Agent（模型）
  ├─ 自己决定调用哪个工具、调用几次
  ├─ 中间件在工具调用前后做安全 / 压缩 / Todo / 文件访问控制
  └─ 可选：把子任务委派给插件子代理（task 工具）
```

因此扩展能力有三种方式，优先级从高到低：

| 需求 | 做法 | 落点 |
|---|---|---|
| 新增一种「可执行能力」 | 加工具 | `harness/tools/` |
| 新增一种「每次调用都要执行的横切逻辑」 | 加中间件 | `harness/middleware/` 或 `harness/` |
| 新增一套「领域工作方法」 | 改 SOP / 加 Skill / 加插件子代理 | `agent_factory.SYSTEM_PROMPT`、`app/skills/`、`app/plugins/` |

## 2. 新增工具

### 2.1 工具契约

工具是普通异步函数，返回**字符串**（通常是 JSON），供模型阅读：

```python
# backend/app/harness/tools/data_tools.py
async def my_tool(arg: str) -> str:
    """一句话说明这个工具做什么。

    Args:
        arg: 参数含义（这段 docstring 就是模型看到的工具说明）。
    """
    return json.dumps({"success": True, "result": ...}, ensure_ascii=False)
```

硬性要求：

1. **docstring 必须与实现一致**——它就是工具的 API 文档，模型据此决定怎么调。
2. 失败也返回结构化 JSON（`success=false` + `error`），不要抛裸异常给模型。
3. 结果控制大小：大结果集要截断并标 `truncated=true`。
4. 不在工具里做权限判断——权限统一由中间件 / `sql_gate` 负责。

### 2.2 注册

```python
# backend/app/harness/tools/__init__.py
def get_data_tools() -> list:
    return [get_table_schema, run_sql, search_knowledge,
            retrieve_knowledge, make_chart, my_tool]
```

`agent_factory` 会把工具统一过 `apply_tool_pipeline`（R9 流水线：pre / guards / execute / post），再传给 `create_deep_agent`。

### 2.3 让工具结果产生富事件（可选）

如果工具返回的是结构化数据，且前端需要专门渲染（表格、图表、SQL 卡），在 `harness/sse_bridge.py::_rich_events` 增加分支：

```python
if name == "my_tool":
    return [{"type": "result", "data": payload["rows"],
             "columns": payload["columns"], "step_id": sid}]
```

不要在工具里直接发 SSE；工具只返回数据，桥接层负责翻译。

## 3. 新增中间件

中间件适合「所有工具调用都要经过」的逻辑。参考 `SqlGateMiddleware`：

```python
from langchain.agents.middleware import AgentMiddleware

class MyMiddleware(AgentMiddleware):
    name = "MyMiddleware"   # 同名会原位替换内置中间件

    async def awrap_tool_call(self, request, handler):
        # 调用前
        result = await handler(request)
        # 调用后
        return result
```

装配位置：`agent_factory._agent_spec()["middleware"]` 与 `get_agent()` 的 `middleware=[...]`。两边都要改——前者决定指纹，后者决定实际对象。

### 当前中间件顺序

```text
TodoListMiddleware            任务清单（plan / step_id 依赖）
FilesystemMiddleware          文件工具白名单（ls/read/write/edit/glob/grep，无 delete）
EventedSummarizationMiddleware 85% 历史摘要 + SSE 事件
ContextBudgetMiddleware       70% 工具结果裁剪
SqlGateMiddleware             run_sql 安全闸（allow/ask/deny + interrupt）
```

## 4. 修改系统提示词 / SOP

`agent_factory.SYSTEM_PROMPT` 是 data 模式基座；`report_sop()`、`doc_sop()` 按模式追加。

规则：

- 安全边界（只读优先、单条 SQL、禁止多语句）写在基座，所有模式继承。
- 模式片段只写「该模式额外要做什么」，不要复制基座。
- 改完提示词，Agent 指纹会变化并自动重建；不需要手动重启。
- 提示词是行为契约：新增限制要同步更新本文档与 `docs/advanced/security.md`。

## 5. 新增 Skill

Skill 是「带说明的能力包」，分两类：

| 类型 | 注册方式 | 运行时行为 |
|---|---|---|
| 纯说明型 | `app/skills/skills/<id>/SKILL.md` 或 `configs/skills.json` | 说明注入 system prompt，不增加工具 |
| 可执行型 | 在 `app/agents/skills.py::AVAILABLE_SKILLS` 注册函数 | 函数作为工具挂载 |

目录约定：

```text
backend/app/skills/skills/<skill_id>/
  SKILL.md          # 必须：name / description / 使用说明
  scripts/...       # 可选：被 Skill 调用的脚本
```

`core/skills_registry.py` 合并三源（configs / 磁盘 / catalog / 插件），按 `disk > config > catalog` 去重，5s mtime 缓存。磁盘上新增目录无需登记即可出现在列表里。

### 个人与全局启停

- 管理员改全局：`PUT /api/v1/config/skills/{id}`
- 用户改个人：`PUT /api/v1/config/preferences`
- 本轮显式选择：请求体 `skills: ["id"]`

三者取交集后才进入 Agent 装配。

## 6. 新增插件子代理

插件目录：

```text
backend/app/plugins/<plugin_id>/
  plugin.json
  agents/<agent>.md       # 子代理说明（frontmatter: name/description）
  skills/<skill>/SKILL.md
  commands/<cmd>.md
  hooks/...
```

`core/plugins.py` 负责安装、启停与解析；`agent_factory._plugin_subagents()` 把启用插件的 `agents/*.md` 转成 deepagents `SubAgent`，通过 `task` 工具委派。

注意：

- 子代理的 prompt 不能为空（deepagents 0.7 的默认 base prompt 为空）。
- hooks 默认关闭；开启后 5s 超时，失败不阻断对话。
- 插件内 Skill 以 `plugin:skill` 命名空间并入技能目录。

## 7. MCP 接入

- 配置：`configs/mcp_servers.json` 或配置中心。
- 工具命名：`mcp_{server}_{tool}`。
- 本轮启用：请求体 `mcp_servers: ["server_id"]`。
- 握手失败只跳过该 server，不影响主流程。

## 8. 请求级上下文

`core/request_context.py` 把下列内容装配成一段 system 上下文：

- 附件（文本类抽取 1500 字预览）
- 引用（表引用会附带「先 get_table_schema」提示）
- 词槽
- 本轮能力说明
- 指定的子代理 / 斜杠命令

新增请求字段时，需要同时改：

1. `ChatRequest`（`api/v1/chat.py`）
2. `request_context` 的装配逻辑
3. 前端 `build_request_context`
4. 本文档与 [对话接口](../api/chat-api.md)

## 9. 测试与验收

```bash
cd backend
.venv/Scripts/python.exe -m pytest tests/ -q     # 当前 72 项
```

重点覆盖：

- `test_harness_assembly.py`：工具集、中间件、指纹、子代理
- `test_sql_guardrails.py`：SQL 闸门与资源护栏
- `test_context_budget.py`：裁剪与摘要
- `test_event_projection.py`：事件 → 消息投影

但**单测不是门禁**。涉及真实链路的改动必须走一次真实 SSE：

```text
thread_id → reasoning? → tool_call → sql → result → token → usage → done
```

历史经验：温度硬编码、事件字段名不匹配、checkpointer 缺失、reasoning 被适配层丢弃，都是单测全绿但真实链路炸。

## 10. 常见坑

| 坑 | 规避 |
|---|---|
| 改了 SOP 但进程里还是旧行为 | 确认改动进了 `_agent_spec()`；指纹覆盖不到的参数等于没改 |
| 工具 docstring 写得比实现好 | 模型会按 docstring 调，必须同步实现 |
| 新增工具后没进 `get_data_tools()` | Agent 看不到它 |
| 在工具里直接 `yield` SSE | 工具只返回数据，事件由 `sse_bridge` 负责 |
| 用 `os.getenv` 读配置 | `.env` 只灌进 `settings`，读不到；统一用 `settings` / 配置中心 |
| 改 `core/llm.py` 的 reasoning 补丁 | 模块加载期执行，必须整进程重启 |
