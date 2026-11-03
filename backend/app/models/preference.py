"""个人能力偏好（2026-10-22）

管理员控制「安装/删除/全局启用」，普通用户只能控制「自己是否启用」。
这里按 (user_name, kind, item_id) 存一条布尔偏好，天然做到：
- 互不影响；
- 切换角色/多人共用实例时各自保留选择；
- 聊天时按「全局启用 ∩ 个人启用 ∩ 本轮显式选择」求交集。

kind: skill | plugin | agent | mcp
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint, func, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class UserCapabilityPref(Base):
    __tablename__ = "user_capability_prefs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="用户名")
    kind: Mapped[str] = mapped_column(String(16), nullable=False, comment="skill / plugin / agent / mcp")
    item_id: Mapped[str] = mapped_column(String(128), nullable=False, comment="能力 id")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, comment="个人是否启用")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    __table_args__ = (
        UniqueConstraint("user_name", "kind", "item_id", name="uq_user_capability"),
        Index("idx_user_capability_user", "user_name"),
    )
