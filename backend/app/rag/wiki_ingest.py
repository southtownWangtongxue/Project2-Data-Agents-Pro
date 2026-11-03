"""OpenWiki Markdown 解析与索引。

OpenWiki 产物是可审计的 Markdown + `.claims/*.json`；本模块只负责把页面
拆成带页面/章节/证据元数据的 section chunk，不执行模型、不依赖 Node。
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

from app.rag.embeddings import store_chunks
from app.utils.log_utils import log

MAX_SECTION_CHARS = 1600
_SKIP_NAMES = {"INSTRUCTIONS.md"}


@dataclass
class WikiPage:
    path: str
    doc_id: str
    title: str
    content_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)
    chunks: list[dict[str, Any]] = field(default_factory=list)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """解析 YAML frontmatter；没有或格式错误时返回空元数据 + 原文。"""
    raw = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not raw.startswith("---\n"):
        return {}, raw
    end = raw.find("\n---", 4)
    if end < 0:
        return {}, raw
    header = raw[4:end]
    body = raw[end + 4 :]
    if body.startswith("\n"):
        body = body[1:]
    try:
        data = yaml.safe_load(header) or {}
        return (data if isinstance(data, dict) else {}), body
    except yaml.YAMLError as exc:
        log.warning("[WikiIngest] frontmatter 解析失败: %s", exc)
        return {}, body


def _heading_sections(body: str, fallback_title: str) -> list[tuple[str, str]]:
    """按 Markdown heading 切 section；忽略代码块中的 #。"""
    lines = body.splitlines()
    sections: list[tuple[str, str]] = []
    path: list[str] = []
    current_title = fallback_title or "概述"
    current_lines: list[str] = []
    in_fence = False
    fence_mark = ""

    def flush() -> None:
        text = "\n".join(current_lines).strip()
        if text:
            sections.append((current_title, text))

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_mark = marker
            elif marker == fence_mark:
                in_fence = False
            current_lines.append(line)
            continue
        if not in_fence:
            match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
            if match:
                flush()
                level = len(match.group(1))
                title = match.group(2).strip()
                path = path[: level - 1]
                path.append(title)
                current_title = " / ".join(path)
                current_lines = [line]
                continue
        current_lines.append(line)
    flush()
    if not sections:
        sections.append((fallback_title or "概述", body.strip()))
    return sections


def _split_long(text: str, max_chars: int = MAX_SECTION_CHARS) -> list[str]:
    """按段落切分超长 section，尽量避免拆开代码块。"""
    if len(text) <= max_chars:
        return [text]
    parts: list[str] = []
    buf: list[str] = []
    size = 0
    in_fence = False
    fence_mark = ""
    for para in text.split("\n\n"):
        stripped = para.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_mark = marker
            elif marker == fence_mark:
                in_fence = False
        if buf and size + len(para) + 2 > max_chars and not in_fence:
            parts.append("\n\n".join(buf).strip())
            buf = []
            size = 0
        buf.append(para)
        size += len(para) + 2
    if buf:
        parts.append("\n\n".join(buf).strip())
    return [p for p in parts if p]


def _claims_for(root: Path, rel_path: Path) -> list[dict[str, Any]]:
    claim_path = root / ".claims" / rel_path.with_suffix(".json")
    if not claim_path.is_file():
        return []
    try:
        data = json.loads(claim_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("[WikiIngest] claims 读取失败 %s: %s", claim_path, exc)
        return []
    claims = data.get("claims") if isinstance(data, dict) else None
    if not isinstance(claims, list):
        return []
    return [c for c in claims if isinstance(c, dict)]


def _iter_markdown(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if path.name in _SKIP_NAMES:
            continue
        yield path


def build_wiki_chunks(
    root: Path,
    *,
    space_id: str,
    version: str,
    status: str = "published",
) -> tuple[list[dict[str, Any]], list[WikiPage]]:
    """解析目录，返回 (chunks, pages)。"""
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"Wiki 目录不存在: {root}")

    chunks: list[dict[str, Any]] = []
    pages: list[WikiPage] = []
    for path in _iter_markdown(root):
        rel = path.relative_to(root)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            log.warning("[WikiIngest] 读取失败 %s: %s", path, exc)
            continue
        front, body = split_frontmatter(text)
        title = str(front.get("title") or "").strip()
        if not title:
            first = next((ln.lstrip("#").strip() for ln in body.splitlines() if ln.startswith("#")), "")
            title = first or path.stem
        rel_text = rel.as_posix()
        doc_id = _sha256(f"{space_id}:{rel_text}")[:32]
        content_hash = _sha256(body)
        claims = _claims_for(root, rel)
        claim_ids = [str(c.get("id") or "") for c in claims if c.get("id")]
        generated = front.get("generated")
        generated_at = ""
        if isinstance(generated, dict):
            generated_at = str(generated.get("at") or "")
        generated_at = generated_at or str(front.get("verified") or "")

        page_meta = {
            "source_type": "wiki",
            "wiki_id": space_id,
            "page": rel_text,
            "title": title,
            "type": str(front.get("type") or "concept"),
            "tags": front.get("tags") or [],
            "claims": claim_ids,
            "generated_at": generated_at,
            "content_hash": content_hash,
            "space_id": space_id,
            "doc_id": doc_id,
            "version": version,
            "status": status,
        }
        page = WikiPage(
            path=rel_text,
            doc_id=doc_id,
            title=title,
            content_hash=content_hash,
            metadata=page_meta,
        )
        for section_title, section_text in _heading_sections(body, title):
            # section_title 可能包含父级路径；用于引用和检索上下文
            for part in _split_long(section_text):
                content = f"# {section_title}\n\n{part}".strip()
                meta = {
                    **page_meta,
                    "section": section_title,
                    "snippet_title": section_title,
                }
                chunks.append({
                    "content": content,
                    "metadata": meta,
                    "space_id": space_id,
                    "doc_id": doc_id,
                    "status": status,
                    "version": version,
                })
        page.chunks = [c for c in chunks if c["doc_id"] == doc_id]
        pages.append(page)
    return chunks, pages


async def index_wiki(
    root: Path,
    *,
    space_id: str,
    version: str,
    collection_name: str = "kb_chunks",
    status: str = "published",
) -> dict[str, Any]:
    """解析并索引一个 Wiki 目录；返回页数/片段数。"""
    chunks, pages = build_wiki_chunks(
        root, space_id=space_id, version=version, status=status
    )
    count = await store_chunks(chunks, collection_name=collection_name)
    return {
        "pages": len(pages),
        "chunks": len(chunks),
        "stored": count,
        "version": version,
        "space_id": space_id,
    }


def wiki_source_hash(root: Path) -> str:
    """目录级内容指纹，用于判断是否需要重新发布。"""
    root = Path(root)
    digest = hashlib.sha256()
    for path in _iter_markdown(root):
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode("utf-8"))
        try:
            digest.update(path.read_bytes())
        except OSError:
            continue
    return digest.hexdigest()
