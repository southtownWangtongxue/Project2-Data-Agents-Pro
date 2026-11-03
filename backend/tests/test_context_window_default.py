"""默认上下文窗口（2026-10-22 起 1M）的回归测试。

背景：主流模型上下文普遍到 1M，旧默认 192K 会让读数条分母与压缩
阈值都偏小（提前压缩、占比虚高）。这里锁死默认值，避免后续回退。
"""
from app.core.usage_metrics import DEFAULT_CONTEXT_WINDOW, context_breakdown


def test_default_context_window_is_1m():
    assert DEFAULT_CONTEXT_WINDOW == 1_000_000


def test_breakdown_uses_default_window_when_unspecified():
    ctx = context_breakdown(system_prompt="你是一个数据分析助手" * 20)
    assert ctx["window"] == DEFAULT_CONTEXT_WINDOW
    assert ctx["used_pct"] >= 0


def test_breakdown_respects_explicit_smaller_window():
    """显式配置的小窗口（如 DeepSeek 128K）不应被默认值覆盖。"""
    ctx = context_breakdown(system_prompt="x" * 1000, window=128_000)
    assert ctx["window"] == 128_000
