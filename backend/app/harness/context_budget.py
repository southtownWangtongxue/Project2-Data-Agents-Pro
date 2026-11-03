"""上下文预算：token 估算与「旧工具结果裁剪」纯函数（2026-10-31）。

策略：
- `trim_ratio`（默认 70%）：把**较早的工具结果**替换为占位摘要，保留最近 N 条原文；
- 历史摘要不再由本模块负责：deepagents 0.7 内置的
  `SummarizationMiddleware` 是 non-mutating 的（用 `_summarization_event` 记录，
  不直接改写 `state["messages"]`），阈值按模型 profile 自动取 0.85 / keep 0.10；
  自研摘要与它并存会重复压缩、互相覆盖状态，因此移除。

设计要点：
- 全部本地估算，不额外调用模型；
- 纯函数便于单测：`estimate_tokens / trim_tool_results / need_trim`；
- 裁剪时**复用原 ToolMessage 的 id**，在 append-only reducer（add_messages /
  `_messages_delta_reducer`）下才是「原位替换」；若新建无 id 的消息会被当成
  新消息追加，导致上下文反而膨胀；
- 上报通过 ContextVar 回调交给 `stream_harness` 转 SSE，中间件不直接依赖网络层。
"""
from __future__ import annotations

import contextvars
from typing import Any, Callable

# ── 阈值（可用环境变量覆盖，便于不同模型调参）──
TRIM_RATIO = 0.70
KEEP_TOOL_RESULTS = 6
# 单条工具结果保留的预览字符数（裁剪后仍保留开头，便于模型理解发生过什么）
TRIM_PREVIEW_CHARS = 240

_budget_reporter: contextvars.ContextVar[Callable[[dict[str, Any]], None] | None] = (
    contextvars.ContextVar("context_budget_reporter", default=None)
)


def set_budget_reporter(cb: Callable[[dict[str, Any]], None] | None) -> None:
    """注册压缩事件回调（stream_harness 用它把事件转成 SSE）。"""
    _budget_reporter.set(cb)


def report_budget_event(payload: dict[str, Any]) -> None:
    cb = _budget_reporter.get()
    if cb is None:
        return
    try:
        cb(payload)
    except Exception:  # noqa: BLE001 —— 上报失败绝不影响对话
        pass


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text") or ""))
        return "".join(parts)
    return str(content or "")


def estimate_tokens(messages: Any) -> int:
    """粗略 token 估算（中文按 ~1.6 字/token，英文按 ~4 字/token）。

    只用于触发阈值判断，不做精确计费；真实用量仍以模型返回的 usage 为准。
    """
    total_chars = 0
    for m in messages or []:
        total_chars += len(_content_text(getattr(m, "content", "")))
        total_chars += 16  # 角色/工具调用等结构开销
    return int(total_chars / 1.6) + 8


def need_trim(used: int, max_tokens: int, ratio: float = TRIM_RATIO) -> bool:
    return max_tokens > 0 and used >= int(max_tokens * ratio)


def trim_tool_results(messages: list[Any], keep_last: int = KEEP_TOOL_RESULTS) -> tuple[list[Any], int]:
    """把较早的工具返回替换为占位摘要，返回 (新消息列表, 被裁剪条数)。

    保留最近 `keep_last` 条工具结果原文（当前任务通常依赖它们）；
    更早的只保留开头 `TRIM_PREVIEW_CHARS` 字符 + 提示语。

    关键：替换消息必须复用原消息 `id`，否则 add_messages / DeltaChannel
    会把它当成新消息追加，旧结果仍在上下文里。
    """
    try:
        from langchain_core.messages import ToolMessage
    except Exception:  # noqa: BLE001 —— 测试环境无 langchain 时退化为不处理
        return messages, 0

    tool_idx = [i for i, m in enumerate(messages) if isinstance(m, ToolMessage)]
    if len(tool_idx) <= keep_last:
        return messages, 0

    stale = set(tool_idx[:-keep_last])
    out: list[Any] = []
    trimmed = 0
    for i, m in enumerate(messages):
        if i not in stale:
            out.append(m)
            continue
        text = _content_text(getattr(m, "content", ""))
        msg_id = getattr(m, "id", None)
        # 无 id 的消息无法原位替换；宁可跳过，也不能制造重复消息
        if not msg_id or len(text) <= TRIM_PREVIEW_CHARS:
            out.append(m)
            continue
        preview = text[:TRIM_PREVIEW_CHARS].replace("\n", " ")
        try:
            replacement = ToolMessage(
                id=msg_id,
                content=(
                    f"[已裁剪的工具结果，原长 {len(text)} 字符，仅保留开头]\n{preview}…"
                ),
                tool_call_id=getattr(m, "tool_call_id", ""),
                name=getattr(m, "name", None),
                artifact=getattr(m, "artifact", None),
            )
            out.append(replacement)
            trimmed += 1
        except Exception:  # noqa: BLE001
            out.append(m)
    return out, trimmed
