"""SSE plan 事件的 todos 兼容测试（0.7: content/status，无 id/title）。"""
from app.harness.sse_bridge import HarnessEventBridge


def _plan(todos):
    bridge = HarnessEventBridge()
    out = bridge.feed(("updates", {"agent": {"todos": todos}}))
    plan = next(e for e in out if e.get("type") == "plan")
    return bridge, plan


def test_content_maps_to_title_and_step_id():
    _, plan = _plan([
        {"content": "查询销售额", "status": "in_progress"},
        {"content": "生成图表", "status": "pending"},
    ])
    assert plan["steps"] == ["查询销售额", "生成图表"]
    assert plan["todos"][0] == {
        "id": "todo-1", "title": "查询销售额", "status": "in_progress",
    }
    assert plan["step_id"] == 1


def test_legacy_id_title_shape_still_supported():
    _, plan = _plan([
        {"id": "t1", "title": "旧格式", "status": "completed"},
    ])
    assert plan["steps"] == ["旧格式"]
    assert plan["todos"][0]["id"] == "t1"


def test_missing_fields_have_fallbacks():
    _, plan = _plan([{"status": "pending"}])
    assert plan["steps"] == ["步骤 1"]
    assert plan["todos"][0]["id"] == "todo-1"
    assert plan["step_id"] == 0
