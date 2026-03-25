from typing import Any, cast

from aiogram.types import CallbackQuery, Message, User


def require_user(user: User | None) -> User:
    assert user is not None
    return cast(User, user)


def require_callback_message(c: CallbackQuery) -> Message:
    message = c.message
    assert message is not None
    return cast(Message, message)


def require_callback_data(c: CallbackQuery) -> str:
    data = c.data
    assert data is not None
    return data


def valid_message_ids(*values: object) -> set[int]:
    return {value for value in values if isinstance(value, int) and value > 0}


def context_metadata(context: Any) -> dict[str, Any]:
    if context is None:
        return {}
    metadata = getattr(context, "metadata", None)
    return metadata if isinstance(metadata, dict) else {}