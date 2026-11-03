"""Agent 插件（Claude Code 风格整合包）—— 解析 / 安装 / 启停 / 运行时抽取

插件 = 多个 **skills + agents + commands + hooks** 的集合：

```
app/plugins/<plugin-id>/
  plugin.json            # 或 .claude-plugin/plugin.json
  skills/<id>/SKILL.md
  agents/<id>.md         # frontmatter: name / description / tools / model
  commands/<id>.md       # frontmatter: name / description；正文支持 {{args}}
  hooks/hooks.json       # {"events": {"chat_start": [{"command": "...", "timeout": 5}]}}
```

运行方式：
- skills：合并进技能目录（配置中心可见，可被模型按需调用）
- agents：注入 `create_deep_agent(subagents=[...])`，模型 task 按需调用；
  输入框 `@Agent` 手动指定时，本轮 system prompt 会强制优先使用
- commands：进入输入框 `/` 命令面板，提交时把 `{{args}}` 替换为用户输入
- hooks：**默认关闭**，仅管理员显式开启后执行，5s 超时、输出截断、写入审计日志
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from app.core.config_manager import get_config_manager
from app.utils.log_utils import log

PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"
STATE_FILE = "plugins.json"
HOOK_TIMEOUT = 5
_CACHE_TTL = 5.0
_cache: dict[str, Any] = {"at": 0.0, "value": []}


class PluginError(ValueError):
    """插件操作失败（消息可直接展示）。"""


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:64] or "plugin"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _frontmatter(path: Path) -> tuple[dict[str, Any], str]:
    try:
        from app.skills.loader import _parse_frontmatter

        meta, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        return meta or {}, body or ""
    except Exception:  # noqa: BLE001
        return {}, ""


def _manifest_of(root: Path) -> dict[str, Any]:
    for cand in (root / ".claude-plugin" / "plugin.json", root / "plugin.json"):
        if cand.is_file():
            return _read_json(cand)
    return {}


def _scan_plugin(root: Path) -> dict[str, Any]:
    manifest = _manifest_of(root)
    skills = [p.name for p in (root / "skills").iterdir() if (p / "SKILL.md").is_file()] \
        if (root / "skills").is_dir() else []

    agents: list[dict[str, Any]] = []
    for md in sorted((root / "agents").glob("*.md")) if (root / "agents").is_dir() else []:
        meta, body = _frontmatter(md)
        agents.append({
            "id": md.stem,
            "name": meta.get("name") or md.stem,
            "description": meta.get("description") or "",
            "tools": meta.get("tools") or [],
            "model": meta.get("model") or "",
            "system_prompt": body.strip(),
        })

    commands: list[dict[str, Any]] = []
    for md in sorted((root / "commands").glob("*.md")) if (root / "commands").is_dir() else []:
        meta, body = _frontmatter(md)
        commands.append({
            "id": md.stem,
            "name": meta.get("name") or f"/{md.stem}",
            "description": meta.get("description") or "",
            "args": meta.get("args") or [],
            "template": body.strip(),
        })

    hooks: dict[str, Any] = {}
    hooks_file = root / "hooks" / "hooks.json"
    if hooks_file.is_file():
        hooks = _read_json(hooks_file).get("events") or {}
    elif isinstance(manifest.get("hooks"), dict):
        hooks = manifest.get("hooks") or {}

    return {
        "manifest": manifest,
        "skills": skills,
        "agents": agents,
        "commands": commands,
        "hooks": hooks,
    }


def _state() -> dict[str, dict[str, Any]]:
    try:
        data = get_config_manager().get(STATE_FILE) or {}
    except Exception:  # noqa: BLE001
        data = {}
    return {str(p.get("id")): p for p in (data.get("plugins") or []) if p.get("id")}


def _save_state(rows: list[dict[str, Any]]) -> None:
    mgr = get_config_manager()
    data = mgr.get(STATE_FILE) or {"plugins": []}
    data["plugins"] = rows
    err = mgr.save(STATE_FILE, data)
    if err:
        raise PluginError(f"保存插件状态失败：{err}")


def list_plugins(force: bool = False) -> list[dict[str, Any]]:
    now = time.monotonic()
    if not force and _cache["value"] and (now - _cache["at"]) < _CACHE_TTL:
        return _cache["value"]

    state = _state()
    rows: list[dict[str, Any]] = []
    if PLUGINS_DIR.is_dir():
        for d in sorted(p for p in PLUGINS_DIR.iterdir() if p.is_dir()):
            info = _scan_plugin(d)
            st = state.get(d.name, {})
            rows.append({
                "id": d.name,
                "name": info["manifest"].get("name") or d.name,
                "version": str(info["manifest"].get("version") or ""),
                "description": info["manifest"].get("description") or "",
                "author": info["manifest"].get("author") or "",
                "path": str(d),
                "skills": info["skills"],
                "agents": [a["id"] for a in info["agents"]],
                "commands": [c["id"] for c in info["commands"]],
                "hooks": list((info["hooks"] or {}).keys()),
                "enabled": bool(st.get("enabled", True)),
                "hooks_enabled": bool(st.get("hooks_enabled", False)),
                "health": {
                    "ok": bool(info["manifest"]) and bool(info["skills"] or info["agents"] or info["commands"]),
                    "issues": [] if info["manifest"] else ["缺少 plugin.json"],
                },
            })

    _cache.update({"at": now, "value": rows})
    return rows


def get_plugin(plugin_id: str) -> dict[str, Any] | None:
    return next((p for p in list_plugins() if p["id"] == plugin_id), None)


def invalidate() -> None:
    _cache.update({"at": 0.0, "value": []})


def _find_root(tmp: Path) -> Path:
    """定位解压后的插件根目录（含 plugin.json 或 agents/skills/commands 的那层）。"""
    candidates = [tmp] + [p for p in tmp.rglob("*") if p.is_dir()]
    for d in candidates:
        if (d / "plugin.json").is_file() or (d / ".claude-plugin" / "plugin.json").is_file():
            return d
    for d in candidates:
        if any((d / name).is_dir() for name in ("skills", "agents", "commands")):
            return d
    raise PluginError("未找到插件清单（plugin.json）或 skills/agents/commands 目录")


def install_zip(data: bytes) -> dict[str, Any]:
    from app.core.skill_import import extract_zip_safely

    tmp = Path(tempfile.mkdtemp(prefix="pluginzip-"))
    try:
        extract_zip_safely(data, tmp)
        return _install_from_dir(_find_root(tmp))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def install_git(url: str, subdir: str | None = None) -> dict[str, Any]:
    from app.core.skill_import import SkillImportError, _parse_git_url

    clone_url, parsed_sub = _parse_git_url(url)
    tmp = Path(tempfile.mkdtemp(prefix="plugingit-"))
    try:
        try:
            proc = subprocess.run(
                ["git", "clone", "--depth", "1", clone_url, str(tmp / "repo")],
                capture_output=True, text=True, timeout=60, check=False,
            )
        except FileNotFoundError as exc:
            raise PluginError("服务器未安装 git，无法从仓库安装插件") from exc
        except subprocess.TimeoutExpired as exc:
            raise PluginError("git clone 超时（60s）") from exc
        if proc.returncode != 0:
            raise PluginError(f"git clone 失败：{(proc.stderr or '')[:160]}")
        src = tmp / "repo"
        rel = subdir or parsed_sub
        if rel:
            src = (src / rel).resolve()
            if not str(src).startswith(str((tmp / "repo").resolve())):
                raise PluginError("子目录路径非法")
        return _install_from_dir(src)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _install_from_dir(root: Path) -> dict[str, Any]:
    info = _scan_plugin(root)
    manifest = info["manifest"]
    pid = _slug(manifest.get("name") or root.name)
    target = PLUGINS_DIR / pid
    if target.exists():
        raise PluginError(f"插件 {pid} 已存在（请先卸载）")
    PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root, target, symlinks=False)
    invalidate()
    log.info("[Plugins] 安装 %s -> %s", pid, target)
    return {"id": pid, "skills": info["skills"],
            "agents": [a["id"] for a in info["agents"]],
            "commands": [c["id"] for c in info["commands"]]}


def set_plugin_state(plugin_id: str, enabled: bool | None = None,
                     hooks_enabled: bool | None = None) -> dict[str, Any]:
    if not (PLUGINS_DIR / plugin_id).is_dir():
        raise PluginError("插件不存在")
    rows = [dict(p) for p in list_plugins(force=True)]
    target = next((p for p in rows if p["id"] == plugin_id), None)
    if target is None:
        raise PluginError("插件不存在")
    if enabled is not None:
        target["enabled"] = bool(enabled)
    if hooks_enabled is not None:
        target["hooks_enabled"] = bool(hooks_enabled)
    _save_state([{k: p.get(k) for k in ("id", "enabled", "hooks_enabled")} for p in rows])
    invalidate()
    return {"ok": True, "plugin": target}


def uninstall(plugin_id: str) -> bool:
    target = PLUGINS_DIR / plugin_id
    if not target.is_dir():
        raise PluginError("插件不存在")
    shutil.rmtree(target)
    rows = [p for p in list_plugins(force=True) if p["id"] != plugin_id]
    _save_state([{k: p.get(k) for k in ("id", "enabled", "hooks_enabled")} for p in rows])
    invalidate()
    log.info("[Plugins] 卸载 %s", plugin_id)
    return True


# ── 运行时抽取 ────────────────────────────────────────────

def enabled_agent_specs() -> list[dict[str, Any]]:
    """启用插件里的子代理定义（供 agent_factory 转 deepagents SubAgent）。"""
    out: list[dict[str, Any]] = []
    for p in list_plugins():
        if not p.get("enabled"):
            continue
        info = _scan_plugin(Path(p["path"]))
        for a in info["agents"]:
            out.append({
                **a,
                "id": f"{p['id']}:{a['id']}",
                "plugin": p["id"],
            })
    return out


def agent_spec(agent_id: str) -> dict[str, Any] | None:
    return next((a for a in enabled_agent_specs() if a["id"] == agent_id), None)


def list_commands() -> list[dict[str, Any]]:
    """内置命令 + 插件命令。"""
    builtin = [
        {"id": "summarize", "name": "/summarize", "description": "总结当前会话要点",
         "plugin": "", "template": "请总结我们这段对话的要点与待办。"},
        {"id": "explain-sql", "name": "/explain-sql", "description": "解释上一条 SQL 的执行逻辑",
         "plugin": "", "template": "请解释上一条 SQL 的执行逻辑与可能的性能问题：{{args}}"},
        {"id": "compact", "name": "/compact", "description": "压缩当前上下文（保留最近对话）",
         "plugin": "", "template": "压缩当前上下文"},
    ]
    out = list(builtin)
    for p in list_plugins():
        if not p.get("enabled"):
            continue
        info = _scan_plugin(Path(p["path"]))
        for c in info["commands"]:
            out.append({**c, "plugin": p["id"], "name": c["name"] or f"/{c['id']}"})
    return out


def run_hooks(event: str, context: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """执行插件 hooks（默认关闭；仅管理员开启的插件会跑）。

    失败/超时只记录，不阻断对话；输出截断到 2KB 写入日志。
    """
    if os.getenv("PLUGIN_HOOKS_DISABLED") == "1":
        return []
    results: list[dict[str, Any]] = []
    ctx = json.dumps(context or {}, ensure_ascii=False)[:2000]
    for p in list_plugins():
        if not (p.get("enabled") and p.get("hooks_enabled")):
            continue
        info = _scan_plugin(Path(p["path"]))
        specs = (info["hooks"] or {}).get(event) or []
        for spec in specs:
            cmd = str(spec.get("command") or "").strip()
            if not cmd:
                continue
            timeout = min(int(spec.get("timeout") or HOOK_TIMEOUT), 15)
            started = time.monotonic()
            status, output = "ok", ""
            try:
                proc = subprocess.run(
                    cmd, shell=True, cwd=p["path"], capture_output=True, text=True,
                    timeout=timeout, env={**os.environ, "PLUGIN_EVENT": event, "PLUGIN_CONTEXT": ctx},
                )
                output = ((proc.stdout or "") + (proc.stderr or ""))[:2000]
                status = "ok" if proc.returncode == 0 else f"exit {proc.returncode}"
            except subprocess.TimeoutExpired:
                status, output = "timeout", ""
            except Exception as exc:  # noqa: BLE001
                status, output = "error", str(exc)[:300]
            ms = int((time.monotonic() - started) * 1000)
            log.info("[Plugins] hook %s/%s %s %sms", p["id"], event, status, ms)
            results.append({"plugin": p["id"], "event": event, "status": status,
                            "ms": ms, "output": output[:500]})
    return results
