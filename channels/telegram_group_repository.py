"""Danh sách nhóm/kênh Telegram chủ bot theo dõi (bảng telegram_groups, migration 036).

Chỉ có danh sách: tin nhắn đọc thẳng từ máy chủ Telegram lúc cần (channels/telegram_user.py).
Tên gợi nhớ lưu chữ thường, duy nhất."""

from __future__ import annotations

from dataclasses import dataclass

from core import database as db


@dataclass(frozen=True, slots=True)
class TgGroup:
    chat_id: int
    alias: str
    title: str
    username: str
    is_channel: bool


def _group(row) -> TgGroup:
    return TgGroup(
        chat_id=int(row["chat_id"]),
        alias=row["alias"],
        title=row["title"],
        username=row["username"],
        is_channel=bool(row["is_channel"]),
    )


@db.with_reconnect
async def list_groups() -> list[TgGroup]:
    await db.ensure_migrations()
    rows = await (await db.get_pool()).fetch(
        "SELECT chat_id, alias, title, username, is_channel FROM telegram_groups ORDER BY alias"
    )
    return [_group(row) for row in rows]


def _chat_id(target: str) -> int | None:
    try:
        return int(target)
    except ValueError:
        return None


@db.with_reconnect
async def resolve_group(target: str) -> TgGroup | None:
    """Theo tên gợi nhớ (không phân biệt hoa thường) hoặc chat_id."""
    await db.ensure_migrations()
    row = await (await db.get_pool()).fetchrow(
        """
        SELECT chat_id, alias, title, username, is_channel
        FROM telegram_groups
        WHERE alias = $1 OR chat_id = $2
        """,
        target.strip().lower(),
        _chat_id(target.strip()),
    )
    return _group(row) if row else None


@db.with_reconnect
async def add_group(chat_id: int, alias: str, title: str, username: str, is_channel: bool) -> None:
    """Thêm hoặc đổi tên gợi nhớ (cùng chat_id). Tên gợi nhớ đã dùng cho nhóm khác ->
    asyncpg.UniqueViolationError."""
    await db.ensure_migrations()
    await (await db.get_pool()).execute(
        """
        INSERT INTO telegram_groups (chat_id, alias, title, username, is_channel)
        VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (chat_id) DO UPDATE SET
            alias = EXCLUDED.alias,
            title = EXCLUDED.title,
            username = EXCLUDED.username,
            is_channel = EXCLUDED.is_channel,
            updated_at = now()
        """,
        chat_id,
        alias.lower(),
        title,
        username,
        is_channel,
    )


@db.with_reconnect
async def remove_group(target: str) -> TgGroup | None:
    """Bỏ theo dõi; trả nhóm vừa bỏ (None nếu không có)."""
    await db.ensure_migrations()
    row = await (await db.get_pool()).fetchrow(
        """
        DELETE FROM telegram_groups
        WHERE alias = $1 OR chat_id = $2
        RETURNING chat_id, alias, title, username, is_channel
        """,
        target.strip().lower(),
        _chat_id(target.strip()),
    )
    return _group(row) if row else None
