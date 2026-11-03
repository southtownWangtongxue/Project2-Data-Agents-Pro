"""Agent 装配的 0.7 兼容性断言。"""
from app.harness.agent_factory import _agent_spec, _filesystem_middleware


def test_agent_spec_enables_todos_and_trim_only_budget():
    spec = _agent_spec()
    assert spec["middleware"][0] == "TodoListMiddleware"
    assert "FilesystemMiddleware" in spec["middleware"]
    assert "SummarizationMiddleware" in spec["middleware"]
    assert "ContextBudgetMiddleware" in spec["middleware"]
    # 85% 自研摘要已移除，交给 deepagents 内置 SummarizationMiddleware
    assert "summary_ratio" not in spec["context_budget"]
    assert "keep_messages" not in spec["context_budget"]


def test_filesystem_middleware_excludes_delete():
    tools = [getattr(t, "name", None) for t in (_filesystem_middleware().tools or [])]
    assert "read_file" in tools
    assert "delete" not in tools


def test_model_profile_aligns_summarization_window():
    """没有 profile 时 deepagents 会按 170K 摘要；写入窗口后应按 0.85 比例。"""
    from deepagents.middleware.summarization import compute_summarization_defaults

    from app.harness.agent_factory import _build_model

    model = _build_model()
    assert int((model.profile or {}).get("max_input_tokens", 0)) > 0
    defaults = compute_summarization_defaults(model)
    assert defaults["trigger"] == ("fraction", 0.85)
    assert defaults["keep"] == ("fraction", 0.1)
