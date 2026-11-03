"""Agent 插件接口（2026-10-22）

- 列表/命令：登录用户可读
- 安装/卸载/启停/hook 开关：仅管理员（hook 具备执行能力，默认关闭）
"""
import asyncio

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.api.v1.config_api import require_admin

router = APIRouter(prefix="/config", tags=["plugins"])


class PluginToggle(BaseModel):
    enabled: bool | None = None
    hooks_enabled: bool | None = None


class PluginGitInstall(BaseModel):
    url: str
    subdir: str | None = None


@router.get("/plugins", summary="插件列表")
async def list_plugins(_user=Depends(get_current_user)):
    from app.core.plugins import list_plugins as _list

    return {"plugins": _list(force=True)}


@router.get("/commands", summary="可用命令（内置 + 插件）")
async def list_commands(_user=Depends(get_current_user)):
    from app.core.plugins import list_commands as _cmds

    return {"commands": _cmds()}


@router.post("/plugins/install/zip", summary="上传 zip 安装插件")
async def install_zip(file: UploadFile = File(...), _admin=Depends(require_admin)):
    from app.core.plugins import PluginError, install_zip as _install

    data = await file.read()
    try:
        result = _install(data)
    except PluginError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, **result}


@router.post("/plugins/install/git", summary="从 Git 仓库安装插件")
async def install_git(body: PluginGitInstall, _admin=Depends(require_admin)):
    from app.core.plugins import PluginError, install_git as _install

    try:
        result = await asyncio.to_thread(_install, body.url, body.subdir)
    except PluginError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, **result}


@router.patch("/plugins/{plugin_id}", summary="启停插件 / hook 开关（管理员）")
async def toggle_plugin(plugin_id: str, body: PluginToggle, _admin=Depends(require_admin)):
    from app.core.plugins import PluginError, set_plugin_state

    try:
        return set_plugin_state(plugin_id, body.enabled, body.hooks_enabled)
    except PluginError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/plugins/{plugin_id}", summary="卸载插件（管理员）")
async def uninstall(plugin_id: str, _admin=Depends(require_admin)):
    from app.core.plugins import PluginError, uninstall as _uninstall

    try:
        _uninstall(plugin_id)
    except PluginError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


__all__ = ["router"]
