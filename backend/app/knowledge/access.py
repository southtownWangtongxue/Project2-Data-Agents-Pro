"""知识空间访问控制。

权限只在服务端解析，检索和工具调用不得信任模型/客户端传入的 user_name 或 space_id。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KbSpace, KbSpaceMember

ROLE_ORDER = {"viewer": 1, "editor": 2, "publisher": 3, "owner": 4}
ROLE_LABELS = {
    "viewer": "只读",
    "editor": "编辑",
    "publisher": "发布",
    "owner": "所有者",
}


@dataclass(frozen=True)
class SpaceAccess:
    space: KbSpace
    role: str

    @property
    def can_edit(self) -> bool:
        return ROLE_ORDER.get(self.role, 0) >= ROLE_ORDER["editor"]

    @property
    def can_publish(self) -> bool:
        return ROLE_ORDER.get(self.role, 0) >= ROLE_ORDER["publisher"]

    @property
    def can_manage_members(self) -> bool:
        return ROLE_ORDER.get(self.role, 0) >= ROLE_ORDER["owner"]


def is_platform_admin(user: dict | None) -> bool:
    return str((user or {}).get("user_type") or "") == "00"


def user_name_of(user: dict | None) -> str:
    return str((user or {}).get("user_name") or "").strip()


def _personal_slug(user_name: str) -> str:
    # 用户名是登录主键，只允许常见字符；替换掉不适合放 URL 的字符
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in user_name)
    return f"personal-{safe}"


def _personal_id(user_name: str) -> str:
    return f"personal-{user_name}"


async def ensure_personal_space(db: AsyncSession, user_name: str) -> KbSpace:
    """确保用户拥有 personal 空间，返回该空间。"""
    name = user_name.strip()
    if not name:
        raise ValueError("user_name 不能为空")
    pid = _personal_id(name)
    existing = await db.get(KbSpace, pid)
    if existing is not None:
        return existing
    space = KbSpace(
        id=pid,
        name=f"{name} 的个人知识库",
        slug=_personal_slug(name),
        type="personal",
        owner_user=name,
        status="active",
    )
    db.add(space)
    db.add(KbSpaceMember(space_id=pid, user_name=name, role="owner"))
    await db.flush()
    return space


async def ensure_personal_spaces_for_all(db: AsyncSession) -> int:
    """启动迁移：为所有未删除用户补齐 personal 空间。"""
    from app.models.user import SysUser

    rows = (
        await db.execute(
            select(SysUser.user_name).where(
                SysUser.status == "0", SysUser.del_flag == "0"
            )
        )
    ).scalars().all()
    created = 0
    for user_name in rows:
        pid = _personal_id(str(user_name))
        if await db.get(KbSpace, pid) is None:
            await ensure_personal_space(db, str(user_name))
            created += 1
    return created


async def access_role(
    db: AsyncSession, space: KbSpace | None, user: dict | None
) -> str | None:
    """返回当前用户在某空间的角色；无权限返回 None。"""
    if space is None or space.status != "active":
        return None
    user_name = user_name_of(user)
    if not user_name:
        return None
    if is_platform_admin(user):
        return "owner"
    if space.owner_user == user_name:
        return "owner"
    member = (
        await db.execute(
            select(KbSpaceMember.role).where(
                KbSpaceMember.space_id == space.id,
                KbSpaceMember.user_name == user_name,
            )
        )
    ).scalar_one_or_none()
    if member in ROLE_ORDER:
        return str(member)
    # org 空间对所有登录用户只读
    if space.type == "org":
        return "viewer"
    return None


async def accessible_space_ids(db: AsyncSession, user: dict | None) -> list[str]:
    """当前用户可检索的空间 id；personal 自动补齐。"""
    user_name = user_name_of(user)
    if not user_name:
        return []
    await ensure_personal_space(db, user_name)
    if is_platform_admin(user):
        stmt = select(KbSpace.id).where(KbSpace.status == "active")
        return [str(x) for x in (await db.execute(stmt)).scalars().all()]
    member_ids = select(KbSpaceMember.space_id).where(
        KbSpaceMember.user_name == user_name
    )
    stmt = select(KbSpace.id).where(
        KbSpace.status == "active",
        or_(
            KbSpace.type == "org",
            KbSpace.owner_user == user_name,
            KbSpace.id.in_(member_ids),
        ),
    )
    return [str(x) for x in (await db.execute(stmt)).scalars().all()]


async def list_accessible_spaces(
    db: AsyncSession, user: dict | None
) -> list[SpaceAccess]:
    """返回当前用户可访问空间及角色，供管理端使用。"""
    user_name = user_name_of(user)
    if not user_name:
        return []
    await ensure_personal_space(db, user_name)
    if is_platform_admin(user):
        stmt = (
            select(KbSpace)
            .where(KbSpace.status == "active")
            .order_by(KbSpace.type, KbSpace.name)
        )
    else:
        member_ids = select(KbSpaceMember.space_id).where(
            KbSpaceMember.user_name == user_name
        )
        stmt = (
            select(KbSpace)
            .where(
                KbSpace.status == "active",
                or_(
                    KbSpace.type == "org",
                    KbSpace.owner_user == user_name,
                    KbSpace.id.in_(member_ids),
                ),
            )
            .order_by(KbSpace.type, KbSpace.name)
        )
    spaces = (await db.execute(stmt)).scalars().all()
    member_roles = {
        str(space_id): str(role)
        for space_id, role in (
            await db.execute(
                select(KbSpaceMember.space_id, KbSpaceMember.role).where(
                    KbSpaceMember.user_name == user_name
                )
            )
        ).all()
    }
    out: list[SpaceAccess] = []
    for space in spaces:
        role = "owner" if is_platform_admin(user) or space.owner_user == user_name else member_roles.get(space.id)
        if role is None and space.type == "org":
            role = "viewer"
        if role in ROLE_ORDER:
            out.append(SpaceAccess(space=space, role=role))
    return out


async def searchable_spaces(db: AsyncSession, user: dict | None) -> list[dict]:
    """用于检索的空间摘要；包含 active_version，上传文档由 uploads 版本承载。

    无请求身份（legacy/系统调用）只允许 org 空间，避免绕过个人/团队权限。
    """
    if not user_name_of(user):
        rows = (
            await db.execute(
                select(KbSpace).where(
                    KbSpace.status == "active", KbSpace.type == "org"
                )
            )
        ).scalars().all()
        return [
            {
                "id": row.id,
                "name": row.name,
                "type": row.type,
                "active_version": row.active_version or "",
            }
            for row in rows
        ]
    accesses = await list_accessible_spaces(db, user)
    return [
        {
            "id": item.space.id,
            "name": item.space.name,
            "type": item.space.type,
            "active_version": item.space.active_version or "",
        }
        for item in accesses
    ]


async def require_space_role(
    db: AsyncSession,
    space_id: str,
    user: dict | None,
    min_role: str = "viewer",
) -> SpaceAccess:
    """校验空间权限；失败抛 403/404。"""
    space = await db.get(KbSpace, space_id)
    if space is None or space.status != "active":
        raise HTTPException(status_code=404, detail="知识空间不存在")
    role = await access_role(db, space, user)
    if role is None:
        raise HTTPException(status_code=403, detail="无权访问该知识空间")
    if ROLE_ORDER.get(role, 0) < ROLE_ORDER.get(min_role, 0):
        raise HTTPException(status_code=403, detail="当前角色无权执行该操作")
    return SpaceAccess(space=space, role=role)


async def space_access_or_none(
    db: AsyncSession, space_id: str, user: dict | None
) -> SpaceAccess | None:
    space = await db.get(KbSpace, space_id)
    if space is None or space.status != "active":
        return None
    role = await access_role(db, space, user)
    return SpaceAccess(space=space, role=role) if role else None
