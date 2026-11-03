"""把旧 kb_* collection 迁移到 v2 kb_chunks（space_id/version/status）。

用法（在 backend 目录，确认 Milvus/Embedding 可用后）：
    .venv/Scripts/python.exe scripts/migrate_kb_v2.py

迁移前请备份 Milvus；脚本可重复执行，会按 space/doc/version 覆盖旧向量。
"""
from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime

from pymilvus import Collection, connections, utility

from app.core.config import settings
from app.models import create_tables, get_db_session
from app.models.knowledge import KbDocument, KbSpace, KbSpaceMember
from app.rag.embeddings import store_chunks

CHUNK_BATCH = 200


def _doc_id(space_id: str, filename: str) -> str:
    return hashlib.sha256(f"{space_id}:{filename}".encode()).hexdigest()[:32]


async def _ensure_space(db, space_id: str, name: str, owner: str, type_: str) -> KbSpace:
    space = await db.get(KbSpace, space_id)
    if space is None:
        space = KbSpace(
            id=space_id, name=name, slug=space_id, type=type_,
            owner_user=owner, status="active", active_version="uploads",
        )
        db.add(space)
    if owner:
        member = (
            await db.execute(
                __import__("sqlalchemy").select(KbSpaceMember).where(
                    KbSpaceMember.space_id == space_id,
                    KbSpaceMember.user_name == owner,
                )
            )
        ).scalar_one_or_none()
        if member is None:
            db.add(KbSpaceMember(space_id=space_id, user_name=owner, role="owner"))
    return space


def _rows(collection: Collection) -> list[dict]:
    out: list[dict] = []
    offset = 0
    while True:
        batch = collection.query(
            expr="id >= 0",
            output_fields=["content", "metadata"],
            limit=CHUNK_BATCH,
            offset=offset,
        )
        if not batch:
            break
        out.extend(batch)
        offset += len(batch)
    return out


async def main() -> None:
    await create_tables()
    connections.connect("default", host=settings.MILVUS_HOST, port=settings.MILVUS_PORT)
    collection_names = [
        c for c in utility.list_collections()
        if c.startswith("kb_") and c != settings.KNOWLEDGE_COLLECTION_NAME
    ]
    if not collection_names:
        print("没有发现旧 kb_* collection")
        return

    db = await get_db_session()
    try:
        for name in collection_names:
            if name == settings.MILVUS_COLLECTION_NAME or name == "knowledge_base":
                space = await _ensure_space(
                    db, "org-general", "通用知识库", "admin", "org"
                )
            else:
                user = name[3:] or "unknown"
                space = await _ensure_space(
                    db, f"personal-{user}", f"{user} 的个人知识库", user, "personal"
                )
            if not utility.has_collection(name):
                continue
            collection = Collection(name)
            collection.load()
            rows = _rows(collection)
            payload = []
            for idx, row in enumerate(rows):
                content = str(row.get("content") or "")
                if not content.strip():
                    continue
                meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
                filename = str(meta.get("filename") or f"legacy-{name}.md")
                doc_id = _doc_id(space.id, filename)
                payload.append({
                    "content": content,
                    "space_id": space.id,
                    "doc_id": doc_id,
                    "status": "published",
                    "version": "uploads",
                    "metadata": {
                        **meta,
                        "source_type": "upload",
                        "filename": filename,
                        "doc_id": doc_id,
                        "chunk_index": idx,
                        "space_id": space.id,
                        "version": "uploads",
                    },
                })
            stored = await store_chunks(payload, collection_name=settings.KNOWLEDGE_COLLECTION_NAME)
            doc_id = _doc_id(space.id, f"legacy-{name}.md")
            doc = await db.get(KbDocument, doc_id)
            if doc is None:
                doc = KbDocument(id=doc_id, space_id=space.id)
                db.add(doc)
            doc.source_type = "upload"
            doc.source_uri = f"legacy/{name}"
            doc.title = f"旧知识库 {name}"
            doc.status = "published"
            doc.version = "uploads"
            doc.published_by = "migration"
            doc.published_at = datetime.utcnow()
            doc.created_by = "migration"
            print(f"{name}: {len(payload)} chunks -> {stored}")
        await db.commit()
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
