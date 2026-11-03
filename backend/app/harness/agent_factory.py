"""Harness 主循环装配工厂(Phase 1)。

用 deepagents.create_deep_agent 装配顶层 Agent:
- 工具:Phase 0 数据能力工具(过 R9 流水线)
- 中间件:TodoListMiddleware(0.7 起需显式开启)+ Filesystem 工具白名单
  (排除 delete)+ SqlGateMiddleware(安全闸)+ 工具结果裁剪
  (历史摘要交给 deepagents 内置的 non-mutating SummarizationMiddleware)
- system_prompt:只读优先 + 工具使用 SOP(分析流程沉淀为提示词规则,
  替代 legacy 的 quality_gate 节点;Phase 3 再迁 Skills)

Agent 为全局单例:构建期变量(模型/工具集)首次调用时确定;每请求变量
(user_name/today/mode)由 chat.py 以 system 消息注入(既有模式)。
"""
from __future__ import annotations

import hashlib
import json
import re
from contextvars import ContextVar
from typing import Any

from langchain.agents.middleware import TodoListMiddleware

from app.core.tool_pipeline import apply_tool_pipeline
from app.core.llm import _resolve_key_and_base, get_current_provider
from app.harness.middleware.context_compression import (
    ContextBudgetMiddleware,
    EventedSummarizationMiddleware,
)
from app.harness.sql_gate_middleware import SqlGateMiddleware
from app.harness.tools import get_data_tools
from app.utils.log_utils import log

SYSTEM_PROMPT = """你是 DataAgent Pro 的数据智能体,基于只读业务数据库回答用户的数据问题。

## 能力边界(硬约束)
- 你只能通过工具访问数据库,禁止凭记忆猜测表名/字段名;写 SQL 前必须先调用
  get_table_schema 了解结构。
- 只读优先:默认只生成 SELECT 类查询。写入/结构变更(INSERT/UPDATE/DELETE/
  DROP/ALTER 等)会被安全闸拦截并要求人工审批,除非用户明确要求且审批通过。
- 禁止多语句(分号分隔的多条 SQL),每条 SQL 只做一件事。

## 标准流程(SOP)
1. 理解问题:需要库内数据时,先 get_table_schema(keywords=问题关键词) 取相关表结构;
2. 生成并执行 SQL:写出单条 SELECT,调用 run_sql(sql, purpose) 执行;
   - 失败时阅读返回的 error,修正 SQL 后重试(最多换 2 种写法);
   - 连续失败就明确告知用户"查不到",不要反复试同一写法;
   - **多表统计/对比必须用单条 SQL(UNION ALL 或 JOIN)一次查完**,不要为每张表
     各发一次 run_sql —— 实测 5 张表发了 5 条,往返与耗时白翻数倍;
   - 需要多步时(≥2 次工具调用)先建 todo 清单再动手,单步简单查询不用建;
3. 分析结果:基于返回的 rows/columns 做统计与洞察(计数/汇总/对比/异常);
4. 可视化:数据适合图表时调用 make_chart 生成图表配置(用户指定了图表类型时,
   通过 chart_type 参数传入);
5. 输出回答:先给结论,再按**分析维度**逐项展开(对比/趋势/构成/异常/排名中相关的),每个维度下标明**数据来源查询**(如「依据:统计各表行数的那次查询」),不得只罗列数字。

## 其它
- 涉及指标口径/系统使用说明/**已上传文档内容**的问题,优先 search_knowledge
  检索知识库(文档问答已并入本模式,不再单独提供 doc 模式);
- 需要核对原文或引用来源时,先调用 retrieve_knowledge 查看结构化证据
  (snippet/citation),再用 search_knowledge 生成回答;回答中的结论标注
  `[wiki:页面#章节]` 或 `[doc:文件名#片段]`;
- 回答使用简体中文;数字保留原始精度,单位写清楚;
- 用户问题超出数据库范围(闲聊/常识)时直接回答,不要强行查库。
"""

_agent: Any = None
# 当前请求的对话模式:影响 SOP 片段选择与 Agent 指纹(模式变化 → 重建 Agent)
_current_mode: ContextVar[str] = ContextVar("harness_mode", default="data")
_agent_fingerprint: str | None = None


def _create(**kwargs: Any) -> Any:
    """间接层:便于测试替换(不建真实模型)。"""
    from app.deepagent.harness import create_deep_agent

    return create_deep_agent(**kwargs)


def report_sop() -> str:
    """report 模式的 SOP 片段(追加在 data SOP 之后)。

    legacy report_workflow 是 report_planner → report_writer → finish 三段,
    核心能力是 RAG 检索 + 结构化报告;Harness 侧由 search_knowledge 工具承担
    检索,报告结构由本片段规定。
    """
    return """

## 当前模式:研究报告(report)

你在生成一份**结构化研究报告**,不是简短问答。流程:
1. 先用 retrieve_knowledge 检索结构化证据,再用 search_knowledge 归纳
   与主题相关的知识库内容(可换关键词多次检索);
2. 资料不足时明确说明缺口,不要用常识填补后冒充检索结论;
3. 输出必须含三部分:**摘要**(3-5 句结论先行)/ **证据链**(分点列依据,
   每条注明来自哪次检索)/ **建议**(可执行的后续动作);
4. 报告使用简体中文,标题分层,长度按主题复杂度自适应,不凑字数。
"""


def doc_sop() -> str:
    """doc 模式的 SOP 片段(文档智读:只在已上传文档范围内作答)。"""
    return """

## 当前模式:文档智读(doc)

用户在问**已上传的文档**内容。流程:
1. 用 search_knowledge 检索文档内容,答案必须落在检索到的片段内;
2. 检索不到时明确回答「文档中未找到相关内容」,禁止凭常识编造文档内容;
3. 引用文档原文时标注出处(文档名/章节),不要改写原意;
4. 回答使用简体中文,简洁直接。
"""


def _build_model():
    """复用 DeepAgent 的模型构建逻辑(显式注入 provider key/base)。"""
    from app.deepagent.harness import _build_model as build

    return build()


def _build_checkpointer():
    """HITL Command(resume) 必须有 checkpointer(与 legacy graph 对齐)。

    优先全局 PlainRedisSaver(Redis 不可用时 workflow 已回退 InMemorySaver),
    再兜底本地 InMemorySaver——缺它时审批恢复段会抛
    "Cannot use Command(resume=...) without checkpointer"。
    """
    from langgraph.checkpoint.memory import InMemorySaver

    from app.graph.workflow import get_checkpointer

    return get_checkpointer() or InMemorySaver()


def get_current_mode() -> str:
    """当前请求的对话模式(由 stream_harness 在装配前设置,默认 data)。"""
    return _current_mode.get() or "data"


def set_current_mode(mode: str | None) -> None:
    """设置当前请求的对话模式(影响 SOP 片段与 Agent 指纹)。"""
    _current_mode.set(mode or "data")


# ── 本轮显式启用的能力(2026-10-19)────────────────────────────────
# 输入框「功能应用」/@ 选择器选中的 Skill 与 MCP:
# - Skill:注册其工具函数(runnable) + 注入说明(SOP)
# - MCP:从 mcp_client 拉取工具并注册(命名空间 mcp_{server}_{tool})
# 进 Agent 指纹:能力变化必须重建 Agent(工具集构建期固化)。
_selected_skills: ContextVar[tuple[str, ...]] = ContextVar(
    "selected_skills", default=()
)
_selected_mcp: ContextVar[tuple[str, ...]] = ContextVar(
    "selected_mcp", default=()
)
# 本轮显式指定的插件子代理（`@Agent`）：不影响工具集，只影响 SOP 提示与优先级
_selected_agents: ContextVar[tuple[str, ...]] = ContextVar(
    "selected_agents", default=()
)


def set_capabilities(
    skills: list[str] | None,
    mcp_servers: list[str] | None,
    agents: list[str] | None = None,
) -> None:
    """设置本轮启用的 Skill / MCP / Agent(由 stream_harness 在装配前调用)。"""
    _selected_skills.set(tuple(sorted(skills or [])))
    _selected_mcp.set(tuple(sorted(mcp_servers or [])))
    _selected_agents.set(tuple(sorted(agents or [])))


def get_selected_skills() -> tuple[str, ...]:
    return _selected_skills.get()


def get_selected_mcp() -> tuple[str, ...]:
    return _selected_mcp.get()


def get_selected_agents() -> tuple[str, ...]:
    return _selected_agents.get()


def _plugin_subagents() -> list[Any]:
    """启用插件里的子代理 → deepagents `SubAgent` 列表。

    只注册插件启用（全局）的代理；本轮 `@Agent` 指定的代理会在 SOP 里
    被要求优先使用，但不会替换工具集（子代理本身通过 `task` 工具调用）。
    """
    try:
        from deepagents import SubAgent

        from app.core.plugins import enabled_agent_specs

        specs = enabled_agent_specs()
    except Exception as exc:  # noqa: BLE001 —— 插件异常不阻断 Agent 装配
        log.warning("[Harness] 插件子代理加载失败(跳过): %s", exc)
        return []

    out: list[Any] = []
    for a in specs:
        name = re.sub(r"[^a-zA-Z0-9_-]", "-", str(a["id"]))[:48]
        try:
            out.append(SubAgent(
                name=name,
                description=str(a.get("description") or a.get("name") or name),
                system_prompt=str(a.get("system_prompt") or ""),
            ))
        except Exception as exc:  # noqa: BLE001
            log.warning("[Harness] 子代理 %s 构建失败: %s", a.get("id"), exc)
    return out


def _system_prompt_for(mode: str) -> str:
    """按模式拼装系统提示词:data 基座 + 模式专属片段。

    模式片段是**追加**而非替换——data 基座里的能力边界与只读硬约束
    对所有模式都成立。mode 未知时只用基座。
    """
    prompt = SYSTEM_PROMPT
    if mode == "report":
        prompt += report_sop()
    elif mode == "doc":
        prompt += doc_sop()

    # 本轮显式启用的 Skill:把说明注入 SOP(无工具的 Skill 只能靠提示词表达)
    skills = get_selected_skills()
    if skills:
        try:
            from app.core.capabilities import list_skills

            index = {s["id"]: s for s in list_skills()}
            lines = []
            for sid in skills:
                info = index.get(sid)
                if not info:
                    continue
                lines.append(f"- **{info['name']}**（{sid}）: {info['description']}")
            if lines:
                prompt += "\n\n## 本轮已启用技能\n" + "\n".join(lines)
        except Exception:  # noqa: BLE001 —— 能力目录异常不影响主流程
            pass

    # 本轮 `@Agent` 指定的插件子代理：要求优先通过 task 工具委派
    agents = get_selected_agents()
    if agents:
        try:
            from app.core.plugins import enabled_agent_specs

            by_id = {a["id"]: a for a in enabled_agent_specs()}
            picked = [by_id[a] for a in agents if a in by_id]
            if picked:
                lines = [f"- **{a.get('name') or a['id']}**（{a['id']}）: {a.get('description') or ''}"
                         for a in picked]
                prompt += (
                    "\n\n## 本轮指定子代理\n"
                    "用户显式指定了以下子代理，**优先**通过 task 工具委派给它们完成对应子任务；"
                    "若其能力不足以完成，再自行处理并说明原因。\n"
                    + "\n".join(lines)
                )
        except Exception:  # noqa: BLE001
            pass
    return prompt


def _agent_spec() -> dict[str, Any]:
    """装配 Agent 的**全部行为影响参数**(单一来源)。

    指纹与构建都从这里取:新增任何影响行为的参数只需加进本 spec,
    指纹自动覆盖——避免「指纹漏了新参数」这类坑(与 _build_model 硬编码
    temperature 是同一种错误模式)。

    刻意不含线程/请求级变量(thread_id、history、runtime_context)——那些
    每次请求都变,进指纹会导致每次都重建。
    """
    from app.deepagent.harness import _resolve_temperature
    from app.core.llm import get_thinking_mode
    from app.deepagent.tools import web_search_tool

    provider = get_current_provider()
    return {
        "system_prompt": _system_prompt_for(get_current_mode()),
        "tools": [getattr(t, "__name__", str(t)) for t in [*get_data_tools(), web_search_tool]],
        "middleware": [
            "TodoListMiddleware",
            "FilesystemMiddleware",
            # 同名替换 deepagents 内置摘要（事件化版本）
            "SummarizationMiddleware",
            "ContextBudgetMiddleware",
            "SqlGateMiddleware",
        ],
        # 工具结果裁剪阈值：窗口变化或阈值调整 → 重建 Agent
        # （历史摘要由 deepagents 内置 SummarizationMiddleware 负责，阈值不在此处）
        "context_budget": {
            "max_tokens": _resolve_context_window(),
            "trim_ratio": 0.70,
            "keep_tool_results": 6,
        },
        "provider": _provider_fingerprint(),
        "temperature": _resolve_temperature(provider),
        # 思考开关进指纹：开关变化 → 自动重建 Agent（model_kwargs 构建期固化）
        "thinking": get_thinking_mode(),
        # 本轮显式启用的能力（工具集构建期固化，必须进指纹）
        "skills": list(get_selected_skills()),
        "mcp_servers": list(get_selected_mcp()),
        # 插件子代理：启用插件变化 / 本轮 @Agent 都会改变装配
        "agents": list(get_selected_agents()),
        "subagents": [
            {"name": a.get("id"), "description": a.get("description")}
            for a in _plugin_agent_index()
        ],
    }


def _plugin_agent_index() -> list[dict[str, Any]]:
    """启用插件子代理的轻量索引（进指纹用，不构建 SubAgent）。"""
    try:
        from app.core.plugins import enabled_agent_specs

        return [
            {"id": a["id"], "description": a.get("description") or ""}
            for a in enabled_agent_specs()
        ]
    except Exception:  # noqa: BLE001
        return []


def _capability_tools() -> list[Any]:
    """本轮启用能力对应的工具：runnable Skill 函数 + 选中 MCP server 的工具。

    - Skill 未在 `AVAILABLE_SKILLS` 注册（纯说明型）→ 不加工具，仅注入 SOP
    - MCP 握手是阻塞 subprocess（有进程缓存），失败只跳过该 server
    """
    tools: list[Any] = []

    skill_ids = get_selected_skills()
    if skill_ids:
        try:
            from app.agents.skills import AVAILABLE_SKILLS
            from app.core.capabilities import canonical_skill_id

            for sid in skill_ids:
                info = AVAILABLE_SKILLS.get(canonical_skill_id(sid))
                if info and callable(info.get("function")):
                    tools.append(info["function"])
        except Exception as exc:  # noqa: BLE001
            log.warning(f"[Harness] Skill 工具加载失败(跳过): {exc}")

    mcp_ids = get_selected_mcp()
    if mcp_ids:
        try:
            from app.mcp_client import get_mcp_tools

            tools.extend(get_mcp_tools(only=set(mcp_ids)))
        except Exception as exc:  # noqa: BLE001
            log.warning(f"[Harness] MCP 工具加载失败(跳过): {exc}")

    return tools


# 内置文件工具白名单：0.7 新增 delete（递归删除），只读分析场景不暴露给模型。
# read_file 必填，否则 FilesystemMiddleware 构造报错。
_FS_TOOLS = ["ls", "read_file", "write_file", "edit_file", "glob", "grep"]


def _filesystem_middleware():
    """同名替换 deepagents 内置 FilesystemMiddleware，只保留白名单工具。

    0.7 起 middleware 中 `.name` 相同的实例会原位替换内置中间件，
    因此这里不需要（也不能）通过 create_deep_agent 直接传 tools=...
    """
    from deepagents.middleware.filesystem import FilesystemMiddleware

    return FilesystemMiddleware(tools=_FS_TOOLS)


def _resolve_context_window() -> int:
    """本轮实际窗口（聊天侧设置，已 clamp 到模型上限）。"""
    try:
        from app.core.llm import resolve_context_window

        return int(resolve_context_window())
    except Exception:  # noqa: BLE001
        return 1_000_000


def _spec_fingerprint(spec: dict[str, Any]) -> str:
    """spec 的稳定指纹(内容哈希,短十六进制,便于日志阅读)。"""
    blob = json.dumps(spec, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def build_harness_agent() -> Any:
    """构建(首次)/返回(全局单例)Harness 主循环 Agent。

    单例按「装配 spec 指纹」缓存:管理台切换模型、改温度、改 SOP 等任一
    行为影响参数变化,下次请求自动重建——否则这些变更必须重启后端才生效
    (Phase 2 实测:换了含 UNION 指引的 SOP 却仍跑旧提示词,baseline 白采一轮)。
    """
    global _agent, _agent_fingerprint
    spec = _agent_spec()
    fingerprint = _spec_fingerprint(spec)
    if _agent is not None and fingerprint == _agent_fingerprint:
        return _agent

    from app.deepagent.tools import web_search_tool

    extra = _capability_tools()
    tools = apply_tool_pipeline([*get_data_tools(), web_search_tool, *extra])

    budget = spec["context_budget"]
    model = _build_model()
    middleware = [
        # 0.7 起 todos 为 opt-in：显式加回，plan/step_id 依赖该 state channel
        TodoListMiddleware(),
        # 同名替换内置 FilesystemMiddleware，去掉 delete 工具
        _filesystem_middleware(),
        # 同名替换内置 SummarizationMiddleware，补 SSE 事件与 /compact 手动触发
        EventedSummarizationMiddleware(model),
        # 工具结果裁剪（70%）：历史摘要由上面的摘要中间件负责
        ContextBudgetMiddleware(
            max_tokens=budget["max_tokens"],
            trim_ratio=budget["trim_ratio"],
            keep_tool_results=budget["keep_tool_results"],
        ),
        SqlGateMiddleware(),
    ]
    subagents = _plugin_subagents()
    _agent = _create(
        model=model,
        tools=tools,
        middleware=middleware,
        system_prompt=spec["system_prompt"],
        checkpointer=_build_checkpointer(),
        # 插件子代理：模型通过 task 工具按需调用；无插件时传空列表
        subagents=subagents or None,
    )
    _agent_fingerprint = fingerprint
    log.info(
        f"[Harness] 主循环装配完成: tools={len(tools)} fingerprint={fingerprint} "
        f"provider={spec['provider']} temperature={spec['temperature']} "
        f"thinking={spec['thinking']}"
    )
    return _agent


def _provider_fingerprint() -> str:
    """当前 provider 的身份标识(id + model + api_base + key 前缀)。

    用于检测管理台/配置变更;不含完整 key,避免泄露到日志。
    """
    provider = get_current_provider()
    if not provider:
        return "default"
    key, base = _resolve_key_and_base(provider)
    return "|".join([
        str(provider.get("id")),
        str(provider.get("model")),
        base or "",
        (key[:6] + "…") if key else "nokey",
    ])


def reset_agent() -> None:
    """清空单例(测试用)。"""
    global _agent, _agent_fingerprint
    _agent = None
    _agent_fingerprint = None
