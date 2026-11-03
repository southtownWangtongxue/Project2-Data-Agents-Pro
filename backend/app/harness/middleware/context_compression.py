"""上下文压缩中间件（LangChain AgentMiddleware，0.7 起只做工具结果裁剪）。

职责边界：
- 本中间件在**每次模型调用前**检查 token 预算，达到 70% 时裁剪较早的工具结果；
- **历史摘要交给 deepagents 0.7 内置的 `SummarizationMiddleware`**：它是
  non-mutating 的（`_summarization_event` + `wrap_model_call`），会把淘汰历史
  落盘到 `/conversation_history/{session_id}.md`，阈值按模型 profile 自动取
  0.85 fraction / keep 0.10；
- 自研摘要若继续存在，会与内置摘要重复触发、互相改写 `state["messages"]`，
  且旧实现没有 `RemoveMessage`，实际上不会删除历史（详见 2026-10-31 升级评估）。

注意：
- 只改 `state["messages"]`，且裁剪消息复用原 id（append-only reducer 下才是原位替换）；
- 阈值/保留条数进 Agent 装配指纹（agent_factory），配置变化会自动重建。
"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from deepagents.backends import StateBackend
from deepagents.middleware.summarization import (
    SummarizationMiddleware,
    SummarizationState,
    compute_summarization_defaults,
)
from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import (
    ExtendedModelResponse,
    ModelRequest,
    ModelResponse,
    hook_config,
)
from langchain_core.messages import ToolMessage

from app.harness.context_budget import (
    KEEP_TOOL_RESULTS,
    TRIM_RATIO,
    estimate_tokens,
    need_trim,
    report_budget_event,
    trim_tool_results,
)
from app.utils.log_utils import log

# 手动 /compact 标志：由 stream_harness 在请求进入时设置，ContextVar 隔离并发请求
_manual_compaction: ContextVar[bool] = ContextVar("manual_compaction", default=False)
# 当前摘要批次的共享状态（dict 跨 asyncio.gather 子任务按引用共享）：
# `_acreate_summary` 在子任务里写 before，父任务 `_build_new_messages_with_path` 再读。
_summary_state: ContextVar[dict[str, int] | None] = ContextVar(
    "summary_state", default=None,
)
# /compact 手动压缩保留的最近消息数（自动摘要仍按 0.85/keep 0.10）
MANUAL_KEEP_MESSAGES = 6


def set_manual_compaction(value: bool) -> None:
    """设置本轮是否由 /compact 手动触发摘要。"""
    _manual_compaction.set(bool(value))


class ContextBudgetMiddleware(AgentMiddleware):
    """工具结果裁剪（70% 阈值）；历史摘要由 deepagents 内置中间件负责。"""

    name = "ContextBudgetMiddleware"

    def __init__(
        self,
        max_tokens: int,
        trim_ratio: float = TRIM_RATIO,
        keep_tool_results: int = KEEP_TOOL_RESULTS,
    ) -> None:
        super().__init__()
        self.max_tokens = int(max_tokens or 0)
        self.trim_ratio = float(trim_ratio)
        self.keep_tool_results = int(keep_tool_results)

    def _trim(self, state: Any) -> dict[str, Any] | None:
        messages = list((state or {}).get("messages") or [])
        if not messages or self.max_tokens <= 0:
            return None
        used = estimate_tokens(messages)
        if not need_trim(used, self.max_tokens, self.trim_ratio):
            return None

        trimmed, removed = trim_tool_results(messages, self.keep_tool_results)
        if removed <= 0:
            return None

        after = estimate_tokens(trimmed)
        report_budget_event({
            "stage": "trim_tools",
            "before_tokens": used,
            "after_tokens": after,
            "max_tokens": self.max_tokens,
            "removed": removed,
        })
        log.info("[ContextBudget] 裁剪旧工具结果: %s 条, %s → %s tokens", removed, used, after)
        return {"messages": trimmed}

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:  # noqa: ARG002
        return self._trim(state)

    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:  # noqa: ARG002
        return self._trim(state)

    @property
    def spec(self) -> dict[str, Any]:
        """进入 Agent 装配指纹（阈值变化 → 重建 Agent）。"""
        return {
            "name": self.name,
            "max_tokens": self.max_tokens,
            "trim_ratio": self.trim_ratio,
            "keep_tool_results": self.keep_tool_results,
        }


class EventedSummarizationMiddleware(SummarizationMiddleware):
    """deepagents 0.7 内置摘要的可观测版本。

    - 同名（SummarizationMiddleware）原位替换内置实例，不改变压缩策略；
    - 摘要模型打 `nostream` / `langsmith:hidden`，内部调用不进入用户可见流；
    - started / completed / failed 通过现有 `report_budget_event` 上报，
      由 stream_harness 转成 `context_compressed` SSE；
    - `/compact` 手动请求时在 `abefore_model` 强制摘要并 `jump_to=end`，
      不调用主模型。
    """

    state_schema = SummarizationState

    @property
    def name(self) -> str:
        # 必须显式返回内置别名，子类默认会回退到类名，导致无法原位替换
        return "SummarizationMiddleware"

    def __init__(self, model: Any) -> None:
        summary_model = model.model_copy(
            update={
                "tags": [
                    *(getattr(model, "tags", None) or []),
                    "nostream",
                    "langsmith:hidden",
                ]
            }
        )
        defaults = compute_summarization_defaults(model)
        super().__init__(summary_model, backend=StateBackend(), **defaults)
        profile = getattr(model, "profile", None) or {}
        self._max_tokens = int(profile.get("max_input_tokens") or 0)

    def _status(self, status: str, **details: Any) -> None:
        shared = _summary_state.get() or {}
        before = int(details.pop("before_tokens", shared.get("before", 0)))
        after = int(details.pop("after_tokens", before))
        payload = {
            "stage": "summarize",
            "status": status,
            "before_tokens": before,
            "after_tokens": after,
            "max_tokens": self._max_tokens,
            **details,
        }
        if status == "completed":
            log.info(
                "[ContextBudget] 摘要完成: %s → %s tokens (file=%s)",
                before, after, details.get("file_path"),
            )
        elif status == "failed":
            log.warning("[ContextBudget] 摘要失败: before=%s tokens", before)
        else:
            log.info("[ContextBudget] 摘要开始: before=%s tokens", before)
        report_budget_event(payload)

    def _should_summarize(self, messages: list[Any], total_tokens: int) -> bool:
        # /compact 无视 0.85 阈值，强制执行一次
        return _manual_compaction.get() or super()._should_summarize(messages, total_tokens)

    def _determine_cutoff_index(self, messages: list[Any]) -> int:
        cutoff = super()._determine_cutoff_index(messages)
        if _manual_compaction.get() and cutoff <= 0 and len(messages) > MANUAL_KEEP_MESSAGES:
            # 默认 keep 是「窗口的 10%」（1M 窗口=100K），小会话会算出 0；
            # 手动 /compact 明确要求压缩，改为保留最近 N 条，保证命令有效。
            cutoff = len(messages) - MANUAL_KEEP_MESSAGES
            # 不要把 tool_call 与它的 ToolMessage 分到两侧，否则摘要后的历史不合法
            while 0 < cutoff < len(messages) and isinstance(messages[cutoff], ToolMessage):
                cutoff -= 1
        return max(0, cutoff)

    async def awrap_model_call(self, request: Any, handler: Any) -> Any:
        # 每次模型调用前重置共享状态；摘要子任务会把 before 写回同一个 dict
        _summary_state.set({})
        return await super().awrap_model_call(request, handler)

    async def _acreate_summary(self, messages_to_summarize: list[Any]) -> str:
        before = estimate_tokens(messages_to_summarize)
        shared = _summary_state.get()
        if shared is not None:
            shared["before"] = before
        self._status("started", before_tokens=before)
        try:
            return await super()._acreate_summary(messages_to_summarize)
        except Exception:
            self._status("failed", before_tokens=before)
            raise

    def _build_new_messages_with_path(
        self, summary: str, file_path: str | None,
    ) -> list[Any]:
        messages = super()._build_new_messages_with_path(summary, file_path)
        shared = _summary_state.get() or {}
        self._status(
            "completed",
            before_tokens=int(shared.get("before", 0)),
            after_tokens=estimate_tokens(messages),
            file_path=file_path,
        )
        return messages

    @hook_config(can_jump_to=["end"])
    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        if not _manual_compaction.get():
            return None

        messages = list((state or {}).get("messages") or [])
        if not messages:
            self._status("skipped", before_tokens=0, after_tokens=0)
            return {"jump_to": "end"}

        async def finish(request: ModelRequest) -> ModelResponse:  # noqa: ARG001
            return ModelResponse(result=[])

        request = ModelRequest(
            model=self.model,
            messages=messages,
            tools=[],
            state=state,
            runtime=runtime,
        )
        response = await self.awrap_model_call(request, finish)
        update = (
            response.command.update
            if isinstance(response, ExtendedModelResponse) and response.command
            else None
        )
        if not isinstance(update, dict):
            self._status("skipped")
            update = {}
        return {**update, "jump_to": "end"}
