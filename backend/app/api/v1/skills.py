"""Skill 管理接口（2026-10-22）

- 导入/删除：**仅管理员**（`require_admin`）
- 个人启停：走 `/config/preferences`（普通用户可用）
- 社区源：管理员维护；浏览与安装由后端代理（避免跨域 + SSRF 防护）
"""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.v1.config_api import require_admin

router = APIRouter(prefix="/config", tags=["skills"])


class SkillCreate(BaseModel):
    id: str
    name: str = ""
    description: str = ""
    body: str = ""
    version: str = "0.1.0"
    overwrite: bool = False


class GitImport(BaseModel):
    url: str
    subdir: str | None = None


class SourceCreate(BaseModel):
    id: str
    name: str = ""
    url: str
    enabled: bool = True


class RegistryInstall(BaseModel):
    item_id: str


def _list_rows() -> list[dict]:
    from app.core.skills_registry import list_skills

    return list_skills(force=True)


@router.post("/skills", summary="在线新建技能")
async def create_skill(body: SkillCreate, _admin=Depends(require_admin)):
    from app.core.skill_import import SkillImportError, create_skill as _create

    try:
        result = _create(
            body.id, body.name or body.id, body.description, body.body,
            version=body.version, overwrite=body.overwrite,
        )
    except SkillImportError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, **result, "skills": _list_rows()}


@router.post("/skills/import/zip", summary="上传 zip 导入技能")
async def import_zip(file: UploadFile = File(...), _admin=Depends(require_admin)):
    from app.core.skill_import import SkillImportError, install_from_zip

    data = await file.read()
    try:
        result = install_from_zip(data)
    except SkillImportError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, **result, "skills": _list_rows()}


@router.post("/skills/import/git", summary="从 Git 仓库导入技能")
async def import_git(body: GitImport, _admin=Depends(require_admin)):
    import asyncio

    from app.core.skill_import import SkillImportError, install_from_git

    try:
        result = await asyncio.to_thread(install_from_git, body.url, body.subdir)
    except SkillImportError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, **result, "skills": _list_rows()}


@router.delete("/skills/{skill_id}", summary="删除磁盘技能（内置拒绝）")
async def delete_skill(skill_id: str, _admin=Depends(require_admin)):
    from app.core.skill_import import SkillImportError, delete_skill as _delete

    try:
        _delete(skill_id)
    except SkillImportError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "skills": _list_rows()}


# ── 社区源 ────────────────────────────────────────────────

@router.get("/skill-sources", summary="社区源列表")
async def list_sources(_admin=Depends(require_admin)):
    from app.core.skill_sources import list_sources as _list

    return {"sources": _list()}


@router.post("/skill-sources", summary="新增/更新社区源")
async def upsert_source(body: SourceCreate, _admin=Depends(require_admin)):
    from app.core.skill_sources import SourceError, list_sources, save_sources

    rows = list_sources()
    row = {"id": body.id, "name": body.name or body.id, "url": body.url, "enabled": body.enabled}
    idx = next((i for i, r in enumerate(rows) if r["id"] == body.id), None)
    if idx is None:
        rows.append(row)
    else:
        rows[idx] = row
    try:
        save_sources(rows)
    except SourceError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "sources": rows}


@router.delete("/skill-sources/{source_id}", summary="删除社区源")
async def delete_source(source_id: str, _admin=Depends(require_admin)):
    from app.core.skill_sources import list_sources, save_sources

    rows = [r for r in list_sources() if r["id"] != source_id]
    save_sources(rows)
    return {"ok": True, "sources": rows}


@router.get("/skill-sources/{source_id}/index", summary="浏览社区源技能索引")
async def source_index(source_id: str, _admin=Depends(require_admin)):
    from app.core.skill_sources import SourceError, fetch_index

    try:
        items = await fetch_index(source_id)
    except SourceError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"items": items}


@router.post("/skill-sources/{source_id}/install", summary="从社区源安装技能")
async def source_install(source_id: str, body: RegistryInstall, _admin=Depends(require_admin)):
    from app.core.skill_sources import SourceError, install_from_registry

    try:
        result = await install_from_registry(source_id, body.item_id)
    except SourceError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 —— 下载/解压异常统一转为 400
        raise HTTPException(400, f"安装失败：{exc}") from exc
    return {"ok": True, **result, "skills": _list_rows()}


__all__ = ["router"]
