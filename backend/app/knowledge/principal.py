"""请求级知识库身份上下文。

工具只能从这里读取当前用户，绝不接受模型/客户端传入的 user_name。
"""
from __future__ import annotations

from contextvars import ContextVar

_current_user: ContextVar[dict | None] = ContextVar("knowledge_user", default=None)


def set_knowledge_user(user: dict | None) -> None:
    _current_user.set(user)


def get_knowledge_user() -> dict | None:
    return _current_user.get()


def clear_knowledge_user() -> None:
    _current_user.set(None)
