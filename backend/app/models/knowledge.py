"""知识库空间、成员、文档、Wiki 版本与审计 ORM。

设计目标：
- 用 space 隔离 personal / team / org 三类知识；
- 角色保存在成员表，权限在检索前实时解析；
- Wiki 发布按 version 保留历史，active_version 决定线上可见版本。
"""
from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


def _uuid() -> str:
    return uuid4().hex


class KbSpace(Base):
    """知识空间。"""

    __tablename__ = "kb_space"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_kb_space_slug"),
        Index("idx_kb_space_type_status", "type", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    slug: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="team",
        comment="personal/team/org",
    )
    owner_user: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active",
        comment="active/archived",
    )
    active_version: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="当前线上 Wiki/文档版本"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )


class KbSpaceMember(Base):
    """空间成员与角色。"""

    __tablename__ = "kb_space_member"
    __table_args__ = (
        UniqueConstraint("space_id", "user_name", name="uq_kb_space_member"),
        Index("idx_kb_space_member_user", "user_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    space_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_name: Mapped[str] = mapped_column(String(30), nullable=False)
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, default="viewer",
        comment="viewer/editor/publisher/owner",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="加入时间"
    )


class KbDocument(Base):
    """空间内的文档（Wiki 页面或上传文件）。"""

    __tablename__ = "kb_document"
    __table_args__ = (
        Index("idx_kb_document_space_status", "space_id", "status"),
        Index("idx_kb_document_space_version", "space_id", "version"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    space_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="upload", comment="wiki/upload"
    )
    source_uri: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="draft",
        comment="draft/published/archived/stale",
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    generated_at: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    published_by: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class KbWikiVersion(Base):
    """Wiki/文档发布版本，用于 staging、active 切换与回滚。"""

    __tablename__ = "kb_wiki_version"
    __table_args__ = (
        UniqueConstraint("space_id", "version", name="uq_kb_wiki_version"),
        Index("idx_kb_wiki_version_space_status", "space_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    space_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="building",
        comment="building/published/failed/superseded",
    )
    document_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_by: Mapped[str] = mapped_column(String(30), nullable=False, default="")


class KbAudit(Base):
    """知识库操作审计。"""

    __tablename__ = "kb_audit"
    __table_args__ = (
        Index("idx_kb_audit_space_created", "space_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    space_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    actor: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    action: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    target_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    target_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
