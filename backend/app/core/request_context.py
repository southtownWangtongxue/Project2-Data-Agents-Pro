"""请求上下文装配：把输入框的结构化载荷翻译成模型可读的上下文块。

输入框提交的载荷（2026-10-19）：
    {
      "text": "...",                  # 渲染后的正文（含 chip 文本）
      "slots": {"topic": "...", ...}, # 词槽填充值
      "attachments": ["<file_id>"],   # 附件 / 长文本附件
      "references": [{"type","id","label"}],  # @ 引用
      "skills": ["weekly_report"],    # 显式启用的技能
      "mcp_servers": ["filesystem"]   # 显式启用的 MCP
    }

本模块只负责「引用/附件/词槽/能力」→ 一段 system 上下文文本；
工具注册（skills / mcp）由 `harness.agent_factory` 处理。
"""
from __future__ import annotations

from typing import Any

from app.core import files_store

_REF_HINT = {
    "table": "数据表：先用 get_table_schema 查看结构，再决定是否 run_sql",
    "doc": "知识库文档：用 search_knowledge 检索相关片段后再回答",
    "message": "会话历史消息：以上下文中的历史轮次为准",
    "chart": "图表：引用其配置与数据摘要，不要凭空编造数值",
    "file": "用户文件：见附件区块",
    "metric": "指标：按知识库中的口径解释",
}


def _render_references(references: list[dict[str, Any]] | None) -> str:
    if not references:
        return ""
    lines: list[str] = []
    for ref in references:
        if not isinstance(ref, dict):
            continue
        rtype = str(ref.get("type") or "unknown")
        label = str(ref.get("label") or ref.get("id") or "")
        rid = str(ref.get("id") or "")
        hint = _REF_HINT.get(rtype, "")
        # 文件类引用直接展开预览
        if rtype == "file" and rid:
            meta = files_store.load_meta(rid)
            if meta:
                preview = (meta.get("preview") or "")[:800]
                lines.append(f"- [文件] {meta.get('name')}（{meta.get('size')} bytes）\n```\n{preview}\n```")
                continue
        suffix = f"（id={rid}）" if rid and rid != label else ""
        lines.append(f"- [{rtype}] {label}{suffix}" + (f"\n  用法：{hint}" if hint else ""))
    if not lines:
        return ""
    return "[用户引用的对象]\n" + "\n".join(lines)


def _render_slots(slots: dict[str, Any] | None) -> str:
    if not slots:
        return ""
    pairs = [f"- {k} = {v}" for k, v in slots.items() if str(v).strip()]
    if not pairs:
        return ""
    return "[模板词槽（已由用户填写，回答时按此理解）]\n" + "\n".join(pairs)


def _render_capabilities(
    skills: list[str] | None,
    mcp_servers: list[str] | None,
    agents: list[str] | None = None,
) -> str:
    items: list[str] = []
    if skills:
        items.append(f"- 技能：{', '.join(skills)}（本轮已启用，优先按该技能流程执行）")
    if mcp_servers:
        items.append(f"- MCP 服务：{', '.join(mcp_servers)}（其工具已注册，按需调用）")
    if agents:
        items.append(f"- 子代理：{', '.join(agents)}（本轮显式指定，优先通过 task 委派）")
    if not items:
        return ""
    return "[本轮启用的能力]\n" + "\n".join(items)


def _render_command(command: str | None) -> str:
    if not command:
        return ""
    return f"[斜杠命令]\n本轮由命令 `/{command}` 触发，请按该命令的意图处理用户输入。"


def build_request_context(
    *,
    references: list[dict[str, Any]] | None = None,
    attachments: list[str] | None = None,
    slots: dict[str, Any] | None = None,
    skills: list[str] | None = None,
    mcp_servers: list[str] | None = None,
    agents: list[str] | None = None,
    command: str | None = None,
) -> str:
    """拼装注入用的上下文块（空内容返回空串，不产生空 system 消息）。"""
    blocks = [
        _render_capabilities(skills, mcp_servers, agents),
        _render_command(command),
        _render_references(references),
        files_store.render_attachment_context(attachments or []),
        _render_slots(slots),
    ]
    body = "\n\n".join(b for b in blocks if b)
    return body
