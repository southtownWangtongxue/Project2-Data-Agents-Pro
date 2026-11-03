"""能力目录（Capability Catalog）——配置中心与输入框的**唯一数据源**。

聚合四类能力，供：
- 配置中心页面（写侧）：展示/编辑
- 输入框「功能应用 / @ 选择器」（读侧）：`GET /api/v1/config/capabilities`
- Harness 装配（运行侧）：按请求选中的 id 注册工具

设计原则：**同一份数据、三个消费方**，避免「配置了但聊天里用不上」。
"""
from __future__ import annotations

from typing import Any

from app.core.config_manager import get_config_manager

TEMPLATES_FILE = "input_templates.json"


def _runnable_skill_ids() -> set[str]:
    """当前代码里真正可运行的 Skill（有对应工具函数）。"""
    try:
        from app.agents.skills import AVAILABLE_SKILLS

        return set(AVAILABLE_SKILLS.keys())
    except Exception:  # noqa: BLE001
        return set()


def canonical_skill_id(skill_id: str) -> str:
    """配置里的 id 与代码注册名的归一化（`external-api` → `external_api`）。"""
    from app.agents.skills import AVAILABLE_SKILLS

    sid = str(skill_id or "")
    if sid in AVAILABLE_SKILLS:
        return sid
    alt = sid.replace("-", "_")
    return alt if alt in AVAILABLE_SKILLS else sid


def list_skills(mode: str | None = None) -> list[dict[str, Any]]:
    """Skill 列表（2026-10-22 改为三源合并：config / 磁盘 / catalog）。

    统一走 `core.skills_registry`，保证「配置中心看到的」与「输入框可选的」
    是同一份数据；磁盘上手工放入的 SKILL.md 也会出现。
    """
    from app.core.skills_registry import list_skills as _registry_skills

    out: list[dict[str, Any]] = []
    for rec in _registry_skills():
        out.append({
            "kind": "skill",
            "id": rec["id"],
            "name": rec.get("name") or rec["id"],
            "description": rec.get("description") or "",
            "icon": rec.get("icon") or "tools",
            "enabled": bool(rec.get("enabled")),
            "modes": rec.get("modes") or ["data"],
            "params": rec.get("params") or {},
            # runnable=False 表示只有说明（SOP 提示），没有可执行工具
            "runnable": bool(rec.get("runnable")),
            "source": rec.get("source") or "builtin",
            "installed": bool(rec.get("installed")),
            "version": rec.get("version") or "",
            "health": rec.get("health") or {"ok": True, "issues": []},
        })
    return out


def list_mcp_servers() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in get_config_manager().mcp_servers:
        cmd = s.get("command") or ""
        out.append({
            "kind": "mcp",
            "id": str(s.get("id") or ""),
            "name": s.get("name") or s.get("id") or "",
            "description": s.get("description") or f"{cmd} {' '.join(s.get('args') or [])}".strip(),
            "enabled": bool(s.get("enabled")),
            "transport": s.get("transport") or "stdio",
            "modes": s.get("modes") or ["data", "report", "doc", "task"],
        })
    return out


def list_templates() -> list[dict[str, Any]]:
    """输入模板（词槽）。文件缺失时返回空列表，不阻塞。"""
    try:
        data = get_config_manager().get(TEMPLATES_FILE) or {}
        return data.get("templates", []) or []
    except Exception:  # noqa: BLE001
        return []


def list_capabilities(mode: str | None = None) -> dict[str, Any]:
    """一次性返回输入框与配置中心所需的全部能力。

    mode 传入时按作用域过滤（输入框只展示当前模式可用的能力）。
    """
    def _in_mode(item: dict[str, Any]) -> bool:
        if not mode:
            return True
        modes = item.get("modes") or []
        return not modes or mode in modes

    skills = [s for s in list_skills() if _in_mode(s)]
    mcp = [s for s in list_mcp_servers() if _in_mode(s)]
    return {
        "skills": skills,
        "mcp_servers": mcp,
        "templates": list_templates(),
        "reference_sources": [
            {"type": "table", "label": "数据表", "hint": "@表名 引用表结构与样例行"},
            {"type": "doc", "label": "知识库文档", "hint": "@文档 引用检索片段"},
            {"type": "message", "label": "会话消息", "hint": "@消息 引用历史轮次"},
            {"type": "chart", "label": "图表", "hint": "@图表 引用图表配置与数据"},
        ],
    }
