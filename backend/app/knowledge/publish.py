"""GitOps Wiki 发布：版本化索引、active_version 切换、回滚与审计。"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.knowledge import KbAudit, KbDocument, KbSpace, KbWikiVersion
from app.rag.embeddings import delete_version_chunks, store_chunks
from app.rag.wiki_ingest import build_wiki_chunks, wiki_source_hash
from app.utils.log_utils import log

_LOCKS: dict[str, asyncio.Lock] = {}


def _lock(space_id: str) -> asyncio.Lock:
    return _LOCKS.setdefault(space_id, asyncio.Lock())


def _now() -> datetime:
    return datetime.utcnow()


def resolve_space_root(space: KbSpace) -> Path:
    """只允许 KNOWLEDGE_WIKI_ROOT/<space_slug>，拒绝路径穿越。"""
    base = Path(settings.KNOWLEDGE_WIKI_ROOT).expanduser().resolve()
    slug = (space.slug or "").strip()
    if not slug or "/" in slug or "\\" in slug or slug in {".", ".."}:
        raise ValueError("空间 slug 非法")
    root = (base / slug).resolve()
    if base != root and base not in root.parents:
        raise ValueError("Wiki 路径越界")
    return root


def _doc_row_id(space_id: str, version: str, page: str) -> str:
    import hashlib

    return hashlib.sha256(f"{space_id}:{version}:{page}".encode("utf-8")).hexdigest()[:32]


async def _audit(
    db: AsyncSession,
    *,
    space_id: str,
    actor: str,
    action: str,
    target_type: str,
    target_id: str = "",
    detail: dict | None = None,
) -> None:
    db.add(KbAudit(
        space_id=space_id,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=json.dumps(detail or {}, ensure_ascii=False),
    ))


async def publish_wiki(
    db: AsyncSession,
    *,
    space: KbSpace,
    version: str,
    commit_sha: str,
    actor: str,
    root: Path | None = None,
) -> dict:
    """发布一个 Wiki 版本。

    流程：building → 解析/embedding 到新 version → 校验 → 切换 active_version。
    任一步失败只标记 failed，旧 active_version 不变。
    """
    version = (version or "").strip()
    if not version:
        raise ValueError("version 不能为空")
    if len(version) > 64:
        raise ValueError("version 过长")

    async with _lock(space.id):
        existing = (
            await db.execute(
                select(KbWikiVersion).where(
                    KbWikiVersion.space_id == space.id,
                    KbWikiVersion.version == version,
                )
            )
        ).scalar_one_or_none()
        if existing and existing.status == "published":
            return {"status": "published", "version": version, "already": True}

        wiki_root = Path(root) if root is not None else resolve_space_root(space)
        if not wiki_root.is_dir():
            raise FileNotFoundError(f"Wiki 目录不存在: {wiki_root}")

        row = existing or KbWikiVersion(
            space_id=space.id, version=version, status="building"
        )
        row.commit_sha = commit_sha or ""
        row.status = "building"
        row.published_by = actor
        if existing is None:
            db.add(row)
        await db.commit()

        try:
            chunks, pages = build_wiki_chunks(
                wiki_root, space_id=space.id, version=version, status="published"
            )
            if not pages or not chunks:
                raise ValueError("Wiki 没有可索引的页面")
            # 失败重试时先清掉同版本残留，避免重复向量
            delete_version_chunks(space.id, version, settings.KNOWLEDGE_COLLECTION_NAME)
            stored = await store_chunks(chunks, collection_name=settings.KNOWLEDGE_COLLECTION_NAME)
            if stored != len(chunks):
                raise RuntimeError(f"向量写入不完整: {stored}/{len(chunks)}")

            # 版本内的文档行（按 version 保留，便于回滚后展示）
            for page in pages:
                doc_row = await db.get(
                    KbDocument, _doc_row_id(space.id, version, page.path)
                )
                if doc_row is None:
                    doc_row = KbDocument(
                        id=_doc_row_id(space.id, version, page.path),
                        space_id=space.id,
                    )
                    db.add(doc_row)
                doc_row.source_type = "wiki"
                doc_row.source_uri = page.path
                doc_row.title = page.title
                doc_row.status = "published"
                doc_row.version = version
                doc_row.content_hash = page.content_hash
                doc_row.generated_at = str(page.metadata.get("generated_at") or "")
                doc_row.published_by = actor
                doc_row.published_at = _now()
                doc_row.created_by = doc_row.created_by or actor
            doc_paths = {p.path for p in pages}
            old_docs = (
                await db.execute(
                    select(KbDocument).where(
                        KbDocument.space_id == space.id,
                        KbDocument.source_type == "wiki",
                        KbDocument.version != version,
                        KbDocument.status == "published",
                    )
                )
            ).scalars().all()
            for doc_row in old_docs:
                if doc_row.source_uri not in doc_paths:
                    doc_row.status = "archived"

            await db.execute(
                update(KbWikiVersion)
                .where(
                    KbWikiVersion.space_id == space.id,
                    KbWikiVersion.status == "published",
                )
                .values(status="superseded")
            )
            row.status = "published"
            row.document_count = len(pages)
            row.chunk_count = stored
            row.source_hash = wiki_source_hash(wiki_root)
            row.published_at = _now()
            space.active_version = version
            await _audit(
                db,
                space_id=space.id,
                actor=actor,
                action="publish_wiki",
                target_type="version",
                target_id=version,
                detail={"commit_sha": commit_sha, "pages": len(pages), "chunks": stored},
            )
            await db.commit()
            return {
                "status": "published",
                "version": version,
                "pages": len(pages),
                "chunks": stored,
            }
        except Exception as exc:
            log.exception("[Knowledge] Wiki 发布失败 space=%s version=%s", space.id, version)
            await db.rollback()
            failed = await db.get(KbWikiVersion, row.id) if row.id else None
            if failed is None:
                failed = (
                    await db.execute(
                        select(KbWikiVersion).where(
                            KbWikiVersion.space_id == space.id,
                            KbWikiVersion.version == version,
                        )
                    )
                ).scalar_one_or_none()
            if failed is not None:
                failed.status = "failed"
                failed.published_by = actor
            await _audit(
                db,
                space_id=space.id,
                actor=actor,
                action="publish_failed",
                target_type="version",
                target_id=version,
                detail={"error": str(exc)[:500]},
            )
            await db.commit()
            raise


async def rollback_wiki(
    db: AsyncSession,
    *,
    space: KbSpace,
    version: str,
    actor: str,
) -> dict:
    """切换 active_version；不重新 embedding。"""
    if space.active_version == version:
        return {"status": "published", "version": version, "already": True}
    target = (
        await db.execute(
            select(KbWikiVersion).where(
                KbWikiVersion.space_id == space.id,
                KbWikiVersion.version == version,
                KbWikiVersion.status.in_(["published", "superseded"]),
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise ValueError("目标版本不存在或不可回滚")

    await db.execute(
        update(KbWikiVersion)
        .where(
            KbWikiVersion.space_id == space.id,
            KbWikiVersion.status == "published",
        )
        .values(status="superseded")
    )
    target.status = "published"
    space.active_version = version
    # 文档行按版本保留；当前线上视图由 active_version 决定
    await _audit(
        db,
        space_id=space.id,
        actor=actor,
        action="rollback_wiki",
        target_type="version",
        target_id=version,
    )
    await db.commit()
    return {"status": "published", "version": version}
