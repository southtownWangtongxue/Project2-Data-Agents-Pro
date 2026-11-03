"""个人能力偏好读写（2026-10-22）。

表：`user_capability_prefs`（见 models/preference.py）。
DB 不可用时全部降级为「跟随全局启用」，不阻断配置页与聊天。
"""
from __future__ import annotations

from typing import Any

from app.utils.log_utils import log


async def load_prefs(user_name: str, kind: str | None = None) -> dict[str, bool]:
    """读取某个用户的偏好：{item_id: enabled}。"""
    if not user_name:
        return {}
    try:
        from sqlalchemy import select

        from app.db.session import _get_session_factory
        from app.models.preference import UserCapabilityPref

        factory = _get_session_factory()
        stmt = select(UserCapabilityPref).where(UserCapabilityPref.user_name == user_name)
        if kind:
            stmt = stmt.where(UserCapabilityPref.kind == kind)
        async with factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
        return {r.item_id: bool(r.enabled) for r in rows}
    except Exception as exc:  # noqa: BLE001 —— 偏好缺失不应让页面 500
        log.warning("[Preferences] 读取失败(按默认处理): %s", exc)
        return {}


async def save_prefs(user_name: str, entries: list[dict[str, Any]]) -> int:
    """批量 upsert：`[{kind, item_id, enabled}]`，返回写入条数。"""
    if not user_name or not entries:
        return 0
    try:
        from sqlalchemy import select

        from app.db.session import _get_session_factory
        from app.models.preference import UserCapabilityPref

        factory = _get_session_factory()
        n = 0
        async with factory() as session:
            for e in entries:
                kind = str(e.get("kind") or "").strip()
                item_id = str(e.get("item_id") or "").strip()
                if not kind or not item_id:
                    continue
                row = (
                    await session.execute(
                        select(UserCapabilityPref).where(
                            UserCapabilityPref.user_name == user_name,
                            UserCapabilityPref.kind == kind,
                            UserCapabilityPref.item_id == item_id,
                        )
                    )
                ).scalar_one_or_none()
                if row is None:
                    session.add(UserCapabilityPref(
                        user_name=user_name, kind=kind, item_id=item_id,
                        enabled=bool(e.get("enabled", True)),
                    ))
                else:
                    row.enabled = bool(e.get("enabled", True))
                n += 1
            await session.commit()
        return n
    except Exception as exc:  # noqa: BLE001
        log.warning("[Preferences] 保存失败: %s", exc)
        return 0


async def overlay_user_enabled(rows: list[dict[str, Any]], user_name: str, kind: str) -> list[dict[str, Any]]:
    """在能力行上叠加个人启用态。

    - `global_enabled`：管理员配置的全局启用
    - `user_enabled`：该用户实际生效值（无偏好时跟随全局）
    """
    prefs = await load_prefs(user_name, kind)
    out: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item_id = str(item.get("id") or "")
        item["global_enabled"] = bool(item.get("enabled"))
        item["user_enabled"] = prefs.get(item_id, bool(item.get("enabled")))
        out.append(item)
    return out


def effective_ids(global_ids: set[str], prefs: dict[str, bool]) -> set[str]:
    """聊天侧求交：全局启用 ∩ 个人启用（个人未表态则跟随全局）。"""
    return {i for i in global_ids if prefs.get(i, True)}
