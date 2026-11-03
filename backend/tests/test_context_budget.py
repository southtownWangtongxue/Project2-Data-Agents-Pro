"""上下文预算纯函数测试（只保留工具结果裁剪）。"""
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph.message import add_messages

from app.harness.context_budget import (
    TRIM_PREVIEW_CHARS,
    estimate_tokens,
    need_trim,
    trim_tool_results,
)


def _tool(i: int, size: int = 2000) -> ToolMessage:
    return ToolMessage(
        id=f"tool-{i}",
        content="x" * size,
        tool_call_id=f"call-{i}",
        name="run_sql",
    )


def test_estimate_tokens_grows_with_content():
    small = [HumanMessage(content="你好")]
    large = [HumanMessage(content="你好" * 500)]
    assert estimate_tokens(large) > estimate_tokens(small)
    assert estimate_tokens([]) >= 0


def test_need_trim_threshold():
    max_tokens = 100_000
    assert not need_trim(10_000, max_tokens)          # 10% 不触发
    assert not need_trim(69_999, max_tokens)          # 未到 70%
    assert need_trim(70_000, max_tokens)              # 70% 触发裁剪
    assert need_trim(85_000, max_tokens)              # 更高占用也触发
    assert not need_trim(1_000, 0)                    # 无窗口不触发


def test_trim_tool_results_keeps_recent_and_truncates_old():
    messages = [HumanMessage(content="查一下")]
    for i in range(10):
        messages.append(_tool(i, 2000))
    out, removed = trim_tool_results(messages, keep_last=6)
    assert removed == 4
    assert len(out) == len(messages)

    tools = [m for m in out if isinstance(m, ToolMessage)]
    # 最近 6 条保持原文
    for m in tools[-6:]:
        assert len(m.content) == 2000
    # 较早 4 条被截断且带说明
    for m in tools[:4]:
        assert len(m.content) < 2000
        assert "已裁剪" in m.content
        assert len(m.content) <= TRIM_PREVIEW_CHARS + 80
        assert m.tool_call_id  # 保持 tool_call 关联，避免工具链断裂


def test_trim_reuses_message_id_so_reducer_replaces_instead_of_appending():
    """append-only reducer 下必须靠同 id 原位替换，否则会重复追加。"""
    messages = [HumanMessage(content="查一下")]
    for i in range(10):
        messages.append(_tool(i, 2000))

    out, removed = trim_tool_results(messages, keep_last=6)
    assert removed == 4
    original_ids = [m.id for m in messages]
    assert [m.id for m in out] == original_ids

    reduced = add_messages(messages, out)
    assert len(reduced) == len(messages)  # 不新增消息
    # 旧工具结果内容被原位替换
    trimmed_tools = [m for m in reduced if isinstance(m, ToolMessage)][:4]
    assert all("已裁剪" in m.content for m in trimmed_tools)
    # 原消息对象未被原地修改
    assert len([m for m in messages if isinstance(m, ToolMessage)][0].content) == 2000


def test_trim_skips_messages_without_id():
    """没有 id 的消息无法原位替换，宁可不裁剪也不能制造重复。"""
    messages = [
        ToolMessage(content="x" * 2000, tool_call_id="call-1", name="run_sql"),
        ToolMessage(content="x" * 2000, tool_call_id="call-2", name="run_sql"),
    ]
    out, removed = trim_tool_results(messages, keep_last=1)
    assert removed == 0
    assert out == messages


def test_trim_noop_when_few_tool_results():
    messages = [HumanMessage(content="hi"), _tool(0), AIMessage(content="ok")]
    out, removed = trim_tool_results(messages, keep_last=6)
    assert removed == 0
    assert out == messages
