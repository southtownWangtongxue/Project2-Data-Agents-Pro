"""技能注册表（Skills Registry）—— 三源合并 + 健康检查（2026-10-22）

为什么需要它：
`config_api.list_skills()` 过去只读 `configs/skills.json`，而真正的技能资产在
`app/skills/skills/<id>/SKILL.md`。结果：手工放进目录的 skill（如 wechat-notify）
在管理页完全不可见，管理员只能安装/卸载内置模板。

三个来源：
1. `configs/skills.json` —— 内置/配置登记（builtin，可无目录）
2. `app/skills/skills/*/SKILL.md` —— 已安装实体（disk，权威）
3. `app/skills/catalog/*` —— 可安装模板（catalog，未安装）

合并规则：按 id 去重，**disk > config > catalog**；disk 存在时以磁盘
frontmatter 为准，config 只补 enabled/modes 等运行参数。
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from app.core.config_manager import get_config_manager
from app.utils.log_utils import log

_SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills" / "skills"
_CATALOG_DIR = Path(__file__).resolve().parent.parent / "skills" / "catalog"
_PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"

# 目录扫描缓存：避免每次列表请求都全盘读 SKILL.md（配置页会频繁刷新）
_CACHE_TTL = 5.0
_cache: dict[str, Any] = {"key": None, "at": 0.0, "value": []}


def _dir_signature(path: Path) -> tuple[int, float]:
    """目录签名（条目数 + 最近 mtime），用于缓存失效判断。"""
    try:
        entries = [p for p in path.iterdir() if p.is_dir()] if path.is_dir() else []
    except OSError:
        return (0, 0.0)
    latest = 0.0
    for e in entries:
        try:
            latest = max(latest, e.stat().st_mtime)
        except OSError:
            continue
    return (len(entries), latest)


def _signature() -> tuple:
    try:
        cfg_at = Path(get_config_manager().path).stat().st_mtime if hasattr(get_config_manager(), "path") else 0
    except Exception:  # noqa: BLE001
        cfg_at = 0
    return (_dir_signature(_SKILLS_DIR), _dir_signature(_CATALOG_DIR),
            _dir_signature(_PLUGINS_DIR), cfg_at)


def _parse_skill_md(path: Path) -> dict[str, Any]:
    """解析 SKILL.md（YAML frontmatter + 正文），失败返回空 meta。"""
    try:
        from app.skills.loader import _parse_frontmatter

        content = path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(content)
        return {"meta": meta or {}, "body": body or ""}
    except Exception as exc:  # noqa: BLE001
        log.warning("[SkillsRegistry] 解析失败 %s: %s", path, exc)
        return {"meta": {}, "body": ""}


def _scripts_of(skill_dir: Path) -> list[str]:
    """技能目录下的可执行脚本（.py/.sh/.js），供 runnable 判定与展示。"""
    out: list[str] = []
    try:
        for p in skill_dir.iterdir():
            if p.is_file() and p.suffix in {".py", ".sh", ".js"}:
                out.append(p.name)
            elif p.is_dir() and p.name in {"scripts", "bin"}:
                out.extend(f"{p.name}/{c.name}" for c in p.iterdir() if c.is_file())
    except OSError:
        pass
    return sorted(out)


def _runnable_ids() -> set[str]:
    try:
        from app.agents.skills import AVAILABLE_SKILLS

        return set(AVAILABLE_SKILLS.keys())
    except Exception:  # noqa: BLE001
        return set()


def _scan_dir(root: Path) -> dict[str, dict[str, Any]]:
    """扫描目录下的技能（每个子目录需有 SKILL.md）。"""
    found: dict[str, dict[str, Any]] = {}
    if not root.is_dir():
        return found
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        md = d / "SKILL.md"
        if not md.is_file():
            continue
        parsed = _parse_skill_md(md)
        meta = parsed["meta"] or {}
        sid = d.name
        description = str(meta.get("description") or "").strip()
        if not description:
            first = next((ln.strip() for ln in parsed["body"].splitlines() if ln.strip()), "")
            description = first.lstrip("# ").strip()[:200]
        scripts = _scripts_of(d)
        found[sid] = {
            "id": sid,
            "name": str(meta.get("name") or sid),
            "description": description,
            "version": str(meta.get("version") or ""),
            "allowed_tools": meta.get("allowed-tools") or meta.get("allowed_tools") or [],
            "path": str(d),
            "scripts": scripts,
            "has_skill_md": True,
            "meta": meta,
        }
    return found


def _health(record: dict[str, Any]) -> dict[str, Any]:
    issues: list[str] = []
    source = record.get("source")
    # builtin（sql_generation / chart_generation）是纯提示型内置能力，没有目录，
    # 不应被判定为「缺少 SKILL.md」，否则配置页会长期挂红点。
    if source in {"disk", "catalog"} and not record.get("has_skill_md"):
        issues.append("缺少 SKILL.md")
    if source == "disk" and not record.get("path"):
        issues.append("目录不存在")
    if not record.get("description"):
        issues.append("描述为空（模型难以判断何时使用）")
    return {"ok": not issues, "issues": issues}


def _merge() -> list[dict[str, Any]]:
    disk = _scan_dir(_SKILLS_DIR)
    catalog = _scan_dir(_CATALOG_DIR)
    config_skills = list(get_config_manager().skills or [])
    runnable = _runnable_ids()

    by_id: dict[str, dict[str, Any]] = {}

    # 3) catalog（最低优先级）
    for sid, item in catalog.items():
        by_id[sid] = {
            **item,
            "source": "catalog",
            "installed": False,
            "enabled": False,
        }

    # 2) config（内置/登记）
    for s in config_skills:
        sid = str(s.get("id") or "").strip()
        if not sid:
            continue
        base = by_id.get(sid, {})
        by_id[sid] = {
            **base,
            "id": sid,
            "name": s.get("name") or base.get("name") or sid,
            "description": s.get("description") or base.get("description") or "",
            "icon": s.get("icon") or "tools",
            "modes": s.get("modes") or ["data"],
            "params": s.get("params") or {},
            "source": base.get("source") if base.get("source") == "catalog" else "builtin",
            "installed": bool(base.get("path")) or sid in disk,
            "enabled": bool(s.get("enabled", True)),
            "path": base.get("path") or "",
            "scripts": base.get("scripts") or [],
            "version": base.get("version") or "",
            "has_skill_md": bool(base.get("has_skill_md")),
        }

    # 1) disk（最高优先级：真实资产在磁盘上，frontmatter 为准）
    for sid, item in disk.items():
        cfg = next((s for s in config_skills if str(s.get("id")) == sid), None) or {}
        by_id[sid] = {
            **by_id.get(sid, {}),
            **item,
            "source": "disk",
            "installed": True,
            # 磁盘存在但配置未登记 → 视为启用（项目自带技能默认可用）
            "enabled": bool(cfg.get("enabled", True)),
            "modes": cfg.get("modes") or ["data"],
            "icon": cfg.get("icon") or "tools",
            "params": cfg.get("params") or {},
        }

    # 4) 插件内 skills（source=plugin，命名空间 `<plugin>:<skill>`）
    try:
        from app.core.plugins import list_plugins

        for p in list_plugins():
            pdir = Path(p["path"]) / "skills"
            for sid, item in _scan_dir(pdir).items():
                key = f"{p['id']}:{sid}"
                by_id[key] = {
                    **item,
                    "id": key,
                    "source": "plugin",
                    "installed": True,
                    "enabled": bool(p.get("enabled")),
                    "plugin": p["id"],
                    "modes": ["data"],
                }
    except Exception as exc:  # noqa: BLE001 —— 插件异常不影响技能列表
        log.warning("[SkillsRegistry] 插件技能扫描失败: %s", exc)

    out: list[dict[str, Any]] = []
    for sid, rec in by_id.items():
        rec = dict(rec)
        rec["kind"] = "skill"
        rec["runnable"] = sid in runnable or sid.replace("-", "_") in runnable
        rec["health"] = _health(rec)
        rec.pop("meta", None)
        out.append(rec)

    out.sort(key=lambda r: (r.get("source") != "disk", r.get("source") != "builtin", r.get("id")))
    return out


def list_skills(force: bool = False) -> list[dict[str, Any]]:
    """三源合并后的技能列表（带 5s mtime 缓存）。"""
    sig = _signature()
    now = time.monotonic()
    if not force and _cache["key"] == sig and (now - _cache["at"]) < _CACHE_TTL:
        return _cache["value"]
    try:
        value = _merge()
    except Exception as exc:  # noqa: BLE001 —— 注册表异常不应打挂配置页
        log.warning("[SkillsRegistry] 合并失败，回退空列表: %s", exc)
        value = []
    _cache.update({"key": sig, "at": now, "value": value})
    return value


def get_skill(skill_id: str) -> dict[str, Any] | None:
    return next((s for s in list_skills() if s["id"] == skill_id), None)


def invalidate() -> None:
    """安装/导入/删除后主动失效缓存。"""
    _cache.update({"key": None, "at": 0.0, "value": []})
