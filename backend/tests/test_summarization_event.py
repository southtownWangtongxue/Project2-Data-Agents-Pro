"""事件化摘要中间件：名称、状态事件与 /compact 跳转路径。"""
import asyncio

from langchain.agents.middleware.types import ExtendedModelResponse, ModelResponse
from langchain_core.messages import HumanMessage
from langgraph.types import Command

from app.harness.agent_factory import _build_model
from app.harness.context_budget import set_budget_reporter
from app.harness.middleware.context_compression import (
    EventedSummarizationMiddleware,
    set_manual_compaction,
)


def _middleware() -> EventedSummarizationMiddleware:
    return EventedSummarizationMiddleware(_build_model())


def test_name_and_state_schema_override_builtin():
    m = _middleware()
    assert m.name == "SummarizationMiddleware"
    assert "_summarization_event" in m.state_schema.__annotations__
    assert "nostream" in (m.model.tags or [])
    assert "langsmith:hidden" in (m.model.tags or [])


def test_status_event_uses_context_compressed_payload():
    events: list[dict] = []
    set_budget_reporter(events.append)
    try:
        m = _middleware()
        m._status("completed", before_tokens=100, after_tokens=10, file_path="/tmp/h.md")
    finally:
        set_budget_reporter(None)

    assert events
    assert events[-1]["stage"] == "summarize"
    assert events[-1]["status"] == "completed"
    assert events[-1]["before_tokens"] == 100
    assert events[-1]["after_tokens"] == 10
    assert events[-1]["file_path"] == "/tmp/h.md"


def test_manual_compaction_jumps_to_end(monkeypatch):
    m = _middleware()

    async def _fake_wrap(request, handler):  # noqa: ARG001
        return ExtendedModelResponse(
            model_response=ModelResponse(result=[]),
            command=Command(update={"_summarization_event": {"cutoff_index": 1}}),
        )

    monkeypatch.setattr(m, "awrap_model_call", _fake_wrap)
    set_manual_compaction(True)
    try:
        update = asyncio.run(
            m.abefore_model({"messages": [HumanMessage(content="hi")]}, object())
        )
    finally:
        set_manual_compaction(False)

    assert update is not None
    assert update["jump_to"] == "end"
    assert update["_summarization_event"] == {"cutoff_index": 1}


def test_manual_off_is_noop():
    m = _middleware()
    set_manual_compaction(False)
    assert asyncio.run(m.abefore_model({"messages": [HumanMessage(content="hi")]}, object())) is None


def test_manual_cutoff_keeps_last_messages_even_below_window():
    m = _middleware()
    messages = [HumanMessage(content=f"m{i}") for i in range(10)]
    set_manual_compaction(True)
    try:
        assert m._determine_cutoff_index(messages) == 4
    finally:
        set_manual_compaction(False)


def test_completed_message_reports_event():
    events: list[dict] = []
    set_budget_reporter(events.append)
    try:
        m = _middleware()
        messages = m._build_new_messages_with_path("摘要正文", "/conversation_history/x.md")
    finally:
        set_budget_reporter(None)

    assert messages
    assert events[-1]["status"] == "completed"
    assert events[-1]["file_path"] == "/conversation_history/x.md"
