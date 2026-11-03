"""知识库管理 API — 空间 / 成员 / 文档 / Wiki 发布 / 审计。"""
from __future__ import annotations

import io
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, optional_user
from app.core.config import settings
from app.db.session import get_db
from app.knowledge.access import (
    ROLE_ORDER,
    SpaceAccess,
    ensure_personal_space,
    list_accessible_spaces,
    require_space_role,
    searchable_spaces,
    space_access_or_none,
    user_name_of,
)
from app.knowledge.publish import publish_wiki, rollback_wiki
from app.knowledge.citations import hit_to_dict
from app.models.knowledge import KbAudit, KbDocument, KbSpace, KbSpaceMember, KbWikiVersion
from app.models.user import SysUser
from app.rag.embeddings import delete_document_chunks
from app.rag.knowledge import upload_document_to_space
from app.rag.retriever import search_spaces

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,78}$")


class SpaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    slug: str = Field(..., min_length=2, max_length=80)
    type: str = Field("team", pattern="^(team|org)$")
    owner_user: str = Field("", max_length=30)


class SpacePatch(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    status: Optional[str] = Field(None, pattern="^(active|archived)$")


class MemberAdd(BaseModel):
    user_name: str = Field(..., min_length=1, max_length=30)
    role: str = Field("viewer", pattern="^(viewer|editor|publisher|owner)$")


class PublishRequest(BaseModel):
    version: str = Field(..., min_length=1, max_length=64)
    commit_sha: str = Field("", max_length=64)


class RollbackRequest(BaseModel):
    version: str = Field(..., min_length=1, max_length=64)


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    top_k: int = Field(5, ge=1, le=20)
    space_id: Optional[str] = None


def _require_admin(user: dict) -> None:
    if user.get("user_type") != "00":
        raise HTTPException(status_code=403, detail="需要管理员权限")


async def _publish_user(
    request: Request,
    user: dict | None = Depends(optional_user),
) -> dict:
    """发布鉴权：service token（CI）或登录用户；权限仍由 space role 校验。"""
    token = request.headers.get("X-Publish-Token", "")
    if settings.KNOWLEDGE_PUBLISH_TOKEN and token == settings.KNOWLEDGE_PUBLISH_TOKEN:
        return {"user_name": "ci-publisher", "user_type": "00", "nick_name": "CI"}
    if not user:
        raise HTTPException(status_code=401, detail="未登录")
    return user


async def _audit(
    db: AsyncSession,
    *,
    space_id: str,
    actor: str,
    action: str,
    target_type: str,
    target_id: str = "",
    detail: str = "",
) -> None:
    db.add(KbAudit(
        space_id=space_id,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=detail,
    ))


_MAX_ARCHIVE_BYTES = 30 * 1024 * 1024
_MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024


def _extract_wiki_archive(data: bytes, dest: Path) -> Path:
    """安全解压 CI 产物，返回包含 Markdown 的根目录。

    只允许相对路径、普通文件；拒绝路径穿越、绝对路径和超限压缩包。
    """
    if not data:
        raise ValueError("归档为空")
    if len(data) > _MAX_ARCHIVE_BYTES:
        raise ValueError("归档超过 30MB 限制")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("不是有效的 zip 归档") from exc

    total = 0
    infos = zf.infolist()
    if len(infos) > 2000:
        raise ValueError("归档文件数超过 2000")
    dest.mkdir(parents=True, exist_ok=True)
    for info in infos:
        name = info.filename.replace("\\", "/")
        parts = Path(name).parts
        if not name or name.startswith("/") or ".." in parts:
            raise ValueError(f"非法归档路径: {name}")
        if info.is_dir():
            continue
        total += int(info.file_size)
        if total > _MAX_UNCOMPRESSED_BYTES:
            raise ValueError("解压后超过 100MB 限制")
        target = (dest / name).resolve()
        if dest.resolve() not in target.parents:
            raise ValueError(f"归档路径越界: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as out:
            shutil.copyfileobj(src, out)

    wiki_root = dest / "openwiki" if (dest / "openwiki").is_dir() else dest
    if not any(wiki_root.rglob("*.md")):
        raise ValueError("归档中没有 Markdown Wiki")
    return wiki_root


def _space_dict(access, doc_count: int = 0) -> dict:
    space = access.space
    return {
        "id": space.id,
        "name": space.name,
        "slug": space.slug,
        "type": space.type,
        "owner_user": space.owner_user,
        "status": space.status,
        "active_version": space.active_version or "",
        "role": access.role,
        "document_count": doc_count,
        "updated_at": space.updated_at.isoformat() if space.updated_at else "",
    }


def _doc_dict(doc: KbDocument) -> dict:
    return {
        "id": doc.id,
        "space_id": doc.space_id,
        "source_type": doc.source_type,
        "source_uri": doc.source_uri,
        "title": doc.title,
        "status": doc.status,
        "version": doc.version,
        "content_hash": doc.content_hash,
        "generated_at": doc.generated_at,
        "published_by": doc.published_by,
        "published_at": doc.published_at.isoformat() if doc.published_at else "",
        "created_at": doc.created_at.isoformat() if doc.created_at else "",
    }


@router.get("/spaces")
async def list_spaces(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    accesses = await list_accessible_spaces(db, user)
    out = []
    for access in accesses:
        count = (
            await db.execute(
                select(func.count()).select_from(KbDocument).where(
                    KbDocument.space_id == access.space.id,
                    KbDocument.deleted_at.is_(None),
                )
            )
        ).scalar_one()
        out.append(_space_dict(access, int(count or 0)))
    return {"spaces": out, "role_order": ROLE_ORDER}


@router.post("/spaces")
async def create_space(
    body: SpaceCreate,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    slug = body.slug.strip().lower()
    if not _SLUG_RE.match(slug):
        raise HTTPException(400, "slug 只允许小写字母、数字、-、_，长度 2-80")
    exists = (
        await db.execute(select(KbSpace).where(KbSpace.slug == slug))
    ).scalar_one_or_none()
    if exists is not None:
        raise HTTPException(409, "slug 已存在")
    owner = (body.owner_user or user_name_of(user)).strip()
    if owner:
        owner_row = await db.get(SysUser, owner)
        if owner_row is None or owner_row.del_flag != "0":
            raise HTTPException(400, "owner_user 不存在")
    space = KbSpace(
        name=body.name.strip(),
        slug=slug,
        type=body.type,
        owner_user=owner,
        status="active",
    )
    db.add(space)
    # id 是 Python 默认值，flush 后才能用于成员/审计外键
    await db.flush()
    if owner:
        db.add(KbSpaceMember(space_id=space.id, user_name=owner, role="owner"))
    await _audit(
        db, space_id=space.id, actor=user_name_of(user),
        action="create_space", target_type="space", target_id=space.id,
    )
    await db.flush()
    # 读取 server_default 时间戳，避免 async 属性懒加载在响应序列化时触发 MissingGreenlet
    await db.refresh(space)
    return {"ok": True, "space": _space_dict(SpaceAccess(space=space, role="owner"))}


@router.patch("/spaces/{space_id}")
async def patch_space(
    space_id: str,
    body: SpacePatch,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    access = await require_space_role(db, space_id, user, "owner")
    space = access.space
    if body.name is not None:
        space.name = body.name.strip()
    if body.status is not None:
        space.status = body.status
    await _audit(
        db, space_id=space.id, actor=user_name_of(user),
        action="update_space", target_type="space", target_id=space.id,
    )
    await db.flush()
    await db.refresh(space)
    return {"ok": True, "space": _space_dict(access)}


@router.get("/spaces/{space_id}/members")
async def list_members(
    space_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_space_role(db, space_id, user, "viewer")
    rows = (
        await db.execute(
            select(KbSpaceMember).where(KbSpaceMember.space_id == space_id)
        )
    ).scalars().all()
    return {"members": [
        {"user_name": r.user_name, "role": r.role,
         "created_at": r.created_at.isoformat() if r.created_at else ""}
        for r in rows
    ]}


@router.post("/spaces/{space_id}/members")
async def add_member(
    space_id: str,
    body: MemberAdd,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_space_role(db, space_id, user, "owner")
    target = await db.get(SysUser, body.user_name.strip())
    if target is None or target.del_flag != "0":
        raise HTTPException(400, "用户不存在")
    row = (
        await db.execute(
            select(KbSpaceMember).where(
                KbSpaceMember.space_id == space_id,
                KbSpaceMember.user_name == body.user_name.strip(),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = KbSpaceMember(
            space_id=space_id, user_name=body.user_name.strip(), role=body.role
        )
        db.add(row)
    else:
        row.role = body.role
    await _audit(
        db, space_id=space_id, actor=user_name_of(user),
        action="set_member", target_type="member", target_id=body.user_name.strip(),
        detail=body.role,
    )
    await db.flush()
    return {"ok": True}


@router.delete("/spaces/{space_id}/members/{user_name}")
async def remove_member(
    space_id: str,
    user_name: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    access = await require_space_role(db, space_id, user, "owner")
    if user_name == access.space.owner_user:
        raise HTTPException(400, "不能移除空间所有者，请先转移所有权")
    row = (
        await db.execute(
            select(KbSpaceMember).where(
                KbSpaceMember.space_id == space_id,
                KbSpaceMember.user_name == user_name,
            )
        )
    ).scalar_one_or_none()
    if row is not None:
        await db.delete(row)
        await _audit(
            db, space_id=space_id, actor=user_name_of(user),
            action="remove_member", target_type="member", target_id=user_name,
        )
    return {"ok": True}


@router.get("/spaces/{space_id}/documents")
async def list_documents(
    space_id: str,
    status: str = Query("", max_length=16),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    access = await require_space_role(db, space_id, user, "viewer")
    stmt = select(KbDocument).where(
        KbDocument.space_id == space_id, KbDocument.deleted_at.is_(None)
    )
    active = access.space.active_version or ""
    if active:
        # 只展示当前线上 Wiki 版本 + 常驻 uploads；历史版本在 versions 页
        stmt = stmt.where(
            or_(
                KbDocument.source_type == "upload",
                KbDocument.version == active,
                KbDocument.version == "uploads",
            )
        )
    if status:
        stmt = stmt.where(KbDocument.status == status)
    rows = (await db.execute(stmt.order_by(KbDocument.updated_at.desc()))).scalars().all()
    return {"documents": [_doc_dict(d) for d in rows]}


@router.post("/spaces/{space_id}/documents")
async def upload_space_document(
    space_id: str,
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    access = await require_space_role(db, space_id, user, "editor")
    if not file.filename:
        raise HTTPException(400, "文件名不能为空")
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ("pdf", "docx", "md", "txt", "py", "json", "csv"):
        raise HTTPException(400, f"不支持的文件格式: .{ext}")
    content = await file.read()
    result = await upload_document_to_space(
        db, space=access.space, file_content=content,
        filename=file.filename, actor=user_name_of(user),
    )
    if result.get("status") != "success":
        raise HTTPException(400, result.get("message") or "文档处理失败")
    await _audit(
        db, space_id=space_id, actor=user_name_of(user),
        action="upload_document", target_type="document",
        target_id=str(result.get("doc_id") or ""),
        detail=file.filename,
    )
    return {"ok": True, **result}


@router.post("/spaces/{space_id}/documents/{doc_id}/archive")
async def archive_document(
    space_id: str,
    doc_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_space_role(db, space_id, user, "publisher")
    doc = await db.get(KbDocument, doc_id)
    if doc is None or doc.space_id != space_id or doc.deleted_at is not None:
        raise HTTPException(404, "文档不存在")
    doc.status = "archived"
    await _audit(
        db, space_id=space_id, actor=user_name_of(user),
        action="archive_document", target_type="document", target_id=doc_id,
    )
    return {"ok": True}


@router.delete("/spaces/{space_id}/documents/{doc_id}")
async def delete_document(
    space_id: str,
    doc_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_space_role(db, space_id, user, "publisher")
    doc = await db.get(KbDocument, doc_id)
    if doc is None or doc.space_id != space_id:
        raise HTTPException(404, "文档不存在")
    doc.deleted_at = datetime.now(timezone.utc)
    doc.status = "archived"
    delete_document_chunks(space_id, doc_id, settings.KNOWLEDGE_COLLECTION_NAME)
    await _audit(
        db, space_id=space_id, actor=user_name_of(user),
        action="delete_document", target_type="document", target_id=doc_id,
    )
    return {"ok": True}


@router.post("/spaces/{space_id}/publish-wiki")
async def publish_space_wiki(
    space_id: str,
    body: PublishRequest,
    user: dict = Depends(_publish_user),
    db: AsyncSession = Depends(get_db),
):
    access = await require_space_role(db, space_id, user, "publisher")
    try:
        result = await publish_wiki(
            db,
            space=access.space,
            version=body.version.strip(),
            commit_sha=body.commit_sha.strip(),
            actor=user_name_of(user),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"发布失败: {exc}") from exc
    return {"ok": True, **result}


@router.post("/spaces/by-slug/{slug}/publish-wiki/archive")
async def publish_space_wiki_archive_by_slug(
    slug: str,
    version: str = Form(...),
    commit_sha: str = Form(""),
    archive: UploadFile = File(...),
    user: dict = Depends(_publish_user),
    db: AsyncSession = Depends(get_db),
):
    """CI 专用：上传 OpenWiki 产物 zip，按 slug 发布，不依赖共享文件系统。"""
    space = (
        await db.execute(select(KbSpace).where(KbSpace.slug == slug.strip()))
    ).scalar_one_or_none()
    if space is None:
        raise HTTPException(404, "知识空间不存在")
    access = await require_space_role(db, space.id, user, "publisher")

    work_root = Path(settings.KNOWLEDGE_WIKI_ROOT).expanduser().resolve() / ".uploads"
    work_root.mkdir(parents=True, exist_ok=True)
    temp_dir = work_root / f"publish-{uuid4().hex}"
    try:
        data = await archive.read()
        wiki_root = _extract_wiki_archive(data, temp_dir)
        result = await publish_wiki(
            db,
            space=access.space,
            version=version.strip(),
            commit_sha=commit_sha.strip(),
            actor=user_name_of(user),
            root=wiki_root,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"发布失败: {exc}") from exc
    finally:
        # 某些 Windows/IDE 环境会拦截批量删除（甚至抛 BaseException）；
        # 清理失败不能把已经成功的发布变成 500。
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except BaseException:  # noqa: BLE001
            pass
    return {"ok": True, **result}


@router.post("/spaces/{space_id}/rollback")
async def rollback_space_wiki(
    space_id: str,
    body: RollbackRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    access = await require_space_role(db, space_id, user, "publisher")
    try:
        result = await rollback_wiki(
            db, space=access.space, version=body.version.strip(),
            actor=user_name_of(user),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, **result}


@router.get("/spaces/{space_id}/versions")
async def list_versions(
    space_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_space_role(db, space_id, user, "publisher")
    rows = (
        await db.execute(
            select(KbWikiVersion)
            .where(KbWikiVersion.space_id == space_id)
            .order_by(KbWikiVersion.created_at.desc())
        )
    ).scalars().all()
    return {"versions": [
        {
            "version": r.version,
            "commit_sha": r.commit_sha,
            "status": r.status,
            "document_count": r.document_count,
            "chunk_count": r.chunk_count,
            "published_by": r.published_by,
            "created_at": r.created_at.isoformat() if r.created_at else "",
            "published_at": r.published_at.isoformat() if r.published_at else "",
        }
        for r in rows
    ], "active_version": (await db.get(KbSpace, space_id)).active_version or ""}


@router.get("/spaces/{space_id}/audit")
async def list_audit(
    space_id: str,
    limit: int = Query(100, ge=1, le=500),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await require_space_role(db, space_id, user, "publisher")
    rows = (
        await db.execute(
            select(KbAudit)
            .where(KbAudit.space_id == space_id)
            .order_by(KbAudit.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {"audit": [
        {
            "id": r.id, "actor": r.actor, "action": r.action,
            "target_type": r.target_type, "target_id": r.target_id,
            "detail": r.detail, "created_at": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]}


@router.get("/spaces/{space_id}/status")
async def space_status(
    space_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    access = await space_access_or_none(db, space_id, user)
    if access is None:
        raise HTTPException(403, "无权访问该知识空间")
    doc_count = (
        await db.execute(
            select(func.count()).select_from(KbDocument).where(
                KbDocument.space_id == space_id, KbDocument.deleted_at.is_(None)
            )
        )
    ).scalar_one()
    chunk_count = (
        await db.execute(
            select(KbWikiVersion.chunk_count).where(
                KbWikiVersion.space_id == space_id,
                KbWikiVersion.version == (access.space.active_version or ""),
            )
        )
    ).scalar_one_or_none() or 0
    return {
        "space_id": space_id,
        "role": access.role,
        "active_version": access.space.active_version or "",
        "document_count": int(doc_count or 0),
        "active_version_chunks": int(chunk_count or 0),
    }


@router.post("/search")
async def search_knowledge_api(
    body: SearchRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    spaces = await searchable_spaces(db, user)
    if body.space_id:
        spaces = [s for s in spaces if s["id"] == body.space_id]
    raw = await search_spaces(body.query, spaces, top_k=body.top_k)
    hits = [
        hit_to_dict(
            content=str(h.get("content") or ""),
            score=float(h.get("score") or 0),
            metadata=h.get("metadata") or {},
            space_id=str(h.get("space_id") or ""),
            space_name=str(h.get("space_name") or ""),
        )
        for h in raw
    ]
    return {"hits": hits, "count": len(hits)}


# ── 旧接口兼容：映射到 personal 空间 ────────────────────────────────

@router.post("/upload")
async def kb_upload(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(400, "文件名不能为空")
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ("pdf", "docx", "md", "txt", "py", "json", "csv"):
        raise HTTPException(400, f"不支持的文件格式: .{ext}")
    space = await ensure_personal_space(db, user_name_of(user))
    result = await upload_document_to_space(
        db, space=space, file_content=await file.read(),
        filename=file.filename, actor=user_name_of(user),
    )
    if result.get("status") != "success":
        raise HTTPException(400, result.get("message") or "文档处理失败")
    await _audit(
        db, space_id=space.id, actor=user_name_of(user),
        action="upload_personal_document", target_type="document",
        target_id=str(result.get("doc_id") or ""), detail=file.filename,
    )
    return {"ok": True, "doc_id": result.get("doc_id"), "chunks": result.get("chunks", 0)}


@router.get("/list")
async def kb_list(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    space = await ensure_personal_space(db, user_name_of(user))
    rows = (
        await db.execute(
            select(KbDocument).where(
                KbDocument.space_id == space.id, KbDocument.deleted_at.is_(None)
            )
        )
    ).scalars().all()
    return {"documents": [_doc_dict(d) for d in rows]}


@router.post("/search/legacy")
async def kb_search_legacy(
    query: str = Query(..., min_length=1),
    top_k: int = Query(5, ge=1, le=20),
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    spaces = await searchable_spaces(db, user)
    raw = await search_spaces(query, spaces, top_k=top_k)
    return {"results": [
        hit_to_dict(
            content=str(h.get("content") or ""),
            score=float(h.get("score") or 0),
            metadata=h.get("metadata") or {},
            space_id=str(h.get("space_id") or ""),
            space_name=str(h.get("space_name") or ""),
        )
        for h in raw
    ]}
