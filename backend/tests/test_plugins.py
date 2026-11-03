"""插件清单解析与安装/卸载回归（2026-10-22）。"""
import io
import json
import zipfile

import pytest

from app.core.plugins import (
    PluginError,
    enabled_agent_specs,
    install_zip,
    list_commands,
    list_plugins,
    uninstall,
)
from app.core.skills_registry import list_skills


def _plugin_zip() -> bytes:
    manifest = {"name": "pytest-plugin", "version": "0.2.0", "description": "单测插件"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("pkg/plugin.json", json.dumps(manifest))
        zf.writestr("pkg/skills/pytest-demo/SKILL.md",
                    "---\nname: pytest-demo\ndescription: demo\n---\n\n# 用法")
        zf.writestr("pkg/agents/helper.md",
                    "---\nname: helper\ndescription: 辅助代理\n---\n\n你负责辅助。")
        zf.writestr("pkg/commands/digest.md",
                    "---\nname: /digest\ndescription: 摘要\n---\n\n请摘要：{{args}}")
        zf.writestr("pkg/hooks/hooks.json", json.dumps({"events": {"chat_end": [{"command": "echo ok"}]}}))
    return buf.getvalue()


def test_plugin_install_and_runtime_extraction():
    pid = "pytest-plugin"
    try:
        result = install_zip(_plugin_zip())
        assert result["id"] == pid
        row = next(p for p in list_plugins(force=True) if p["id"] == pid)
        assert row["enabled"] is True
        assert row["hooks_enabled"] is False  # 默认关闭
        assert "helper" in row["agents"]

        # 子代理 / 命令 / 插件内技能都可被运行时读到
        assert any(a["id"].endswith(":helper") for a in enabled_agent_specs())
        assert any(c["id"] == "digest" for c in list_commands())
        assert any(s["source"] == "plugin" for s in list_skills(force=True))
    finally:
        uninstall(pid)
    assert all(p["id"] != pid for p in list_plugins(force=True))


def test_plugin_zip_without_manifest_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("random/readme.txt", "no plugin here")
    with pytest.raises(PluginError):
        install_zip(buf.getvalue())
