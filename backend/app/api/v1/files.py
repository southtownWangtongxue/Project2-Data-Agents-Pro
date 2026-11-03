"""文件上传接口（输入框附件 / 长文本转附件）。

- POST   /api/v1/files            multipart 上传，返回元数据
- POST   /api/v1/files/longtext   长文本直接落成附件（前端粘贴超阈值时调用）
- GET    /api/v1/files/{file_id}  读取元数据（引用回放 / 预览）
- DELETE /api/v1/files/{file_id}  删除
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.core import files_store

router = APIRouter(prefix="/files", tags=["files"])


@router.post("", summary="上传附件")
async def upload_file(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    data = await file.read()
    try:
        meta = files_store.save_upload(file.filename or "attachment", data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    meta["uploaded_by"] = user.get("user_name", "")
    return meta


class LongTextRequest(BaseModel):
    text: str = Field(..., min_length=1, description="长文本内容")
    name: str = Field("粘贴的长文本.txt", description="附件显示名")


@router.post("/longtext", summary="长文本转附件")
async def create_longtext(body: LongTextRequest, user: dict = Depends(get_current_user)):
    """粘贴超长文本时转成 .txt 附件：输入框只留摘要，完整内容仍可被模型检索。"""
    meta = files_store.save_upload(
        body.name if body.name.lower().endswith(".txt") else f"{body.name}.txt",
        body.text.encode("utf-8"),
        kind="longtext",
    )
    meta["uploaded_by"] = user.get("user_name", "")
    return meta


@router.get("/{file_id}", summary="读取附件元数据")
async def get_file(file_id: str, _user=Depends(get_current_user)):
    meta = files_store.load_meta(file_id)
    if not meta:
        raise HTTPException(404, "附件不存在")
    return {k: v for k, v in meta.items() if k != "path"}


@router.delete("/{file_id}", summary="删除附件")
async def remove_file(file_id: str, _user=Depends(get_current_user)):
    if not files_store.delete_file(file_id):
        raise HTTPException(404, "附件不存在")
    return {"ok": True}
