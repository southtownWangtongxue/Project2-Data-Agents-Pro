"""个人能力偏好接口（2026-10-22）

普通用户可读写自己的启用集；不涉及安装/删除（那些仍走 require_admin）。
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import get_current_user

router = APIRouter(prefix="/config", tags=["config"])


class PrefEntry(BaseModel):
    kind: str = Field(..., description="skill | plugin | agent | mcp")
    item_id: str
    enabled: bool


class PrefPayload(BaseModel):
    entries: list[PrefEntry] = Field(default_factory=list)


@router.get("/preferences", summary="我的能力启停偏好")
async def get_preferences(user: dict = Depends(get_current_user)):
    from app.core.preferences import load_prefs

    prefs = await load_prefs(str(user.get("user_name") or ""))
    return {
        "user_name": user.get("user_name"),
        "preferences": [{"item_id": k, "enabled": v} for k, v in prefs.items()],
    }


@router.put("/preferences", summary="保存能力启停偏好（个人级）")
async def put_preferences(body: PrefPayload, user: dict = Depends(get_current_user)):
    from app.core.preferences import save_prefs

    n = await save_prefs(
        str(user.get("user_name") or ""),
        [e.model_dump() for e in body.entries],
    )
    return {"ok": True, "saved": n}
