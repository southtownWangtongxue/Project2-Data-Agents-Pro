"""社区 Skill 源（Registry）—— 自定义索引地址 + 浏览 + 下载安装（2026-10-22）

设计：
- 管理员在配置中心维护 `configs/skill_sources.json`（名称 / 索引 URL / 启用）
- 后端代理拉取索引与 zip（避免浏览器跨域，也便于统一做 SSRF 防护）
- 索引格式兼容两种：
  1) `{"skills": [{id,name,description,download_url,version}]}`
  2) 直接数组 `[{...}]`
安全：仅 http(s)、拒绝内网/回环地址、限制响应体大小、手动校验重定向目标。
"""
from __future__ import annotations

import ipaddress
import json
import socket
from typing import Any
from urllib.parse import urlparse

from app.core.config_manager import get_config_manager
from app.utils.log_utils import log

FILE = "skill_sources.json"
MAX_INDEX_BYTES = 512 * 1024
MAX_ZIP_BYTES = 10 * 1024 * 1024


class SourceError(ValueError):
    """社区源错误（可直接提示用户）。"""


def _assert_public_url(url: str) -> str:
    u = (url or "").strip()
    parsed = urlparse(u)
    if parsed.scheme not in {"http", "https"}:
        raise SourceError("只支持 http(s) 地址")
    host = parsed.hostname or ""
    if not host:
        raise SourceError("地址缺少主机名")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except OSError as exc:
        raise SourceError(f"域名解析失败：{host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise SourceError("禁止访问内网/回环地址")
    return u


def list_sources() -> list[dict[str, Any]]:
    try:
        data = get_config_manager().get(FILE) or {}
        return [
            {"id": s.get("id"), "name": s.get("name") or s.get("id"),
             "url": s.get("url"), "enabled": bool(s.get("enabled", True))}
            for s in (data.get("sources") or [])
            if s.get("id")
        ]
    except Exception:  # noqa: BLE001
        return []


def save_sources(rows: list[dict[str, Any]]) -> None:
    mgr = get_config_manager()
    data = mgr.get(FILE) or {"sources": []}
    data["sources"] = rows
    err = mgr.save(FILE, data)
    if err:
        raise SourceError(f"保存失败：{err}")


def get_source(source_id: str) -> dict[str, Any] | None:
    return next((s for s in list_sources() if s["id"] == source_id), None)


async def _fetch(url: str, max_bytes: int) -> bytes:
    """带 SSRF 校验的 GET（最多一次重定向）。"""
    import httpx

    _assert_public_url(url)
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
        resp = await client.get(url)
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("location") or ""
            if not loc:
                raise SourceError("重定向缺少 Location")
            nxt = loc if loc.startswith("http") else str(httpx.URL(url).join(loc))
            _assert_public_url(nxt)
            resp = await client.get(nxt)
        if resp.status_code != 200:
            raise SourceError(f"拉取失败：HTTP {resp.status_code}")
        body = resp.content
        if len(body) > max_bytes:
            raise SourceError("响应体超过大小限制")
        return body


async def fetch_index(source_id: str) -> list[dict[str, Any]]:
    src = get_source(source_id)
    if not src:
        raise SourceError("社区源不存在")
    raw = await _fetch(str(src.get("url") or ""), MAX_INDEX_BYTES)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceError("索引不是合法 JSON") from exc
    items = data.get("skills") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise SourceError("索引格式应为 {skills:[...]} 或数组")
    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict) or not it.get("id"):
            continue
        out.append({
            "id": str(it.get("id")),
            "name": it.get("name") or it.get("id"),
            "description": it.get("description") or "",
            "version": it.get("version") or "",
            "download_url": it.get("download_url") or it.get("url") or "",
        })
    return out


async def install_from_registry(source_id: str, item_id: str) -> dict[str, Any]:
    """从社区源下载 zip 并安装。"""
    from app.core.skill_import import install_from_zip

    items = await fetch_index(source_id)
    item = next((i for i in items if i["id"] == item_id), None)
    if not item:
        raise SourceError(f"源中不存在技能 {item_id}")
    url = str(item.get("download_url") or "")
    if not url:
        raise SourceError("该条目缺少 download_url")
    body = await _fetch(url, MAX_ZIP_BYTES)
    log.info("[SkillSources] 下载 %s (%s bytes) from %s", item_id, len(body), source_id)
    return install_from_zip(body)
