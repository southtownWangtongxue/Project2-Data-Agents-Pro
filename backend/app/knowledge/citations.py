"""知识库引用格式化，统一 live/history/API 三种出口。"""
from __future__ import annotations

from typing import Any


def build_citation(
    *,
    source_type: str,
    page: str = "",
    section: str = "",
    filename: str = "",
    chunk_index: int | None = None,
) -> str:
    if source_type == "wiki" and page:
        return f"wiki:{page}" + (f"#{section}" if section else "")
    if filename:
        suffix = f"#chunk-{chunk_index}" if chunk_index is not None else ""
        return f"doc:{filename}{suffix}"
    return "doc:unknown"


def hit_to_dict(
    *,
    content: str,
    score: float,
    metadata: dict[str, Any] | None,
    space_id: str = "",
    space_name: str = "",
) -> dict[str, Any]:
    meta = metadata or {}
    source_type = str(meta.get("source_type") or "wiki")
    page = str(meta.get("page") or "")
    section = str(meta.get("section") or "")
    filename = str(meta.get("filename") or "")
    chunk_index = meta.get("chunk_index")
    try:
        chunk_index_int = int(chunk_index) if chunk_index is not None else None
    except (TypeError, ValueError):
        chunk_index_int = None
    citation = build_citation(
        source_type=source_type,
        page=page,
        section=section,
        filename=filename,
        chunk_index=chunk_index_int,
    )
    label = section or page or filename or "知识片段"
    return {
        "snippet": content,
        "score": float(score),
        "source_type": source_type,
        "source_label": label,
        "space_id": space_id or str(meta.get("space_id") or ""),
        "space_name": space_name,
        "doc_id": str(meta.get("doc_id") or ""),
        "wiki_id": str(meta.get("wiki_id") or ""),
        "page": page,
        "section": section,
        "filename": filename,
        "chunk_index": chunk_index_int,
        "citation": citation,
    }


def format_context(hits: list[dict[str, Any]], max_chars: int = 12_000) -> str:
    parts: list[str] = []
    used = 0
    for hit in hits:
        head = f"[{hit.get('citation')}] {hit.get('source_label')}"
        body = str(hit.get("snippet") or "")
        block = f"{head}\n{body}".strip()
        if used + len(block) > max_chars:
            break
        parts.append(block)
        used += len(block)
    return "\n\n".join(parts)
