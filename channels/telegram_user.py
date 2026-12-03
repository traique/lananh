"""Đọc nhóm/kênh Telegram bằng TÀI KHOẢN Telegram của chủ bot (MTProto qua Telethon).

CHỈ ĐỌC: không gửi tin, không tham gia nhóm, không đánh dấu đã đọc (lấy lịch sử không
làm mất số tin chưa đọc trên điện thoại). Đọc được mọi nhóm/kênh tài khoản là thành viên,
kể cả riêng tư hay bật "hạn chế lưu nội dung", và kênh công khai chưa tham gia (@tên).

Khác Zalo (gateway nghe nhóm 24/7 rồi lưu tin vào DB): Telegram giữ lịch sử trên máy chủ,
nên chỉ khi có lệnh (/nhomtl, /dangnoitl, /tongkettl) mới kết nối lấy đúng khoảng cần đọc
- không nhận update, không bảng lưu tin.

Bộ nhớ (Render 512 MB): telethon nạp lười ở lần dùng đầu (~35 MB, ở lại tới lần khởi động
sau); ``receive_updates=False``; mỗi lần lấy tối đa ``MAX_MESSAGES`` tin, đổi ngay thành
tuple nhỏ (Telethon lấy 100 tin/lượt nên chỉ ~100 đối tượng Message sống cùng lúc), mỗi tin
cắt ở ``_MAX_TEXT`` ký tự; ngắt kết nối sau ``_IDLE_SEC`` giây không dùng.

Cấu hình: TELEGRAM_USER_API_ID, TELEGRAM_USER_API_HASH, TELEGRAM_USER_SESSION (chuỗi phiên
sinh bằng scripts/telegram_login.py, docs/telegram-nhom.md). Chuỗi phiên = toàn quyền tài
khoản: chỉ đọc từ biến môi trường, không lưu DB, không ghi log.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterable, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, NamedTuple

from core import config

logger = logging.getLogger(__name__)

MAX_MESSAGES = 2000  # trần tin mỗi lần đọc (như tin nhóm Zalo, zalo_summary)
MAX_CHATS = 500  # trần hội thoại quét cho /nhomtl
_SCAN_FACTOR = 2  # tin không chữ (ảnh không chú thích, sticker) không tính: quét tối đa gấp đôi
_MAX_TEXT = 2000
_IDLE_SEC = 10 * 60
_CALL_TIMEOUT_SEC = 90
# Telegram bắt chờ dưới ngưỡng này thì Telethon tự chờ; lâu hơn thì báo người dùng.
_FLOOD_SLEEP_SEC = 5
_DEVICE = "Lan Anh bot (chỉ đọc)"

NOT_CONFIGURED = (
    "Chưa bật đọc nhóm Telegram: cần đặt TELEGRAM_USER_API_ID, TELEGRAM_USER_API_HASH và "
    "TELEGRAM_USER_SESSION trên Render (cách lấy: docs/telegram-nhom.md)."
)
SESSION_EXPIRED = (
    "Phiên đăng nhập Telegram của bot đã hết hiệu lực (bị đăng xuất ở Cài đặt → Thiết bị, "
    "hoặc dùng cùng lúc ở 2 nơi). Chạy lại scripts/telegram_login.py rồi thay "
    "TELEGRAM_USER_SESSION trên Render."
)

# @ten_kenh, t.me/ten_kenh, https://telegram.me/ten_kenh (tên công khai 4-32 ký tự).
_USERNAME_RE = re.compile(
    r"(?:@|(?:https?://)?(?:t|telegram)\.me/)([A-Za-z][A-Za-z0-9_]{3,31})/?", re.IGNORECASE
)


class TelegramUserError(Exception):
    """Lỗi đọc Telegram; ``str(exc)`` là câu báo cho người dùng."""


@dataclass(frozen=True, slots=True)
class TgChat:
    chat_id: int  # ID có dấu của Telethon: kênh/siêu nhóm -100..., nhóm thường âm
    title: str
    is_channel: bool  # kênh (chỉ admin đăng) - còn lại là nhóm
    members: int | None = None
    username: str = ""  # tên công khai, "" = riêng tư


class TgMessage(NamedTuple):
    """Cùng thứ tự cột với tin nhóm Zalo (channels/zalo_summary._transcript)."""

    sender_id: str
    sender_name: str
    content: str
    sent_at: datetime
    quote_text: str = ""


def configured() -> bool:
    return bool(
        config.TELEGRAM_USER_API_ID
        and config.TELEGRAM_USER_API_HASH
        and config.TELEGRAM_USER_SESSION
    )


def parse_username(token: str) -> str | None:
    """Tên công khai từ @kenh, t.me/kenh; không phải tên công khai -> None."""
    match = _USERNAME_RE.fullmatch(token.strip())
    return match.group(1) if match else None


# ─── Đổi đối tượng Telethon thành dữ liệu nhỏ (thuần, test bằng đối tượng giả) ──────


def _display_name(entity: Any) -> str:
    if entity is None:
        return ""
    title = getattr(entity, "title", None)
    if title:
        return str(title).strip()
    parts = [getattr(entity, "first_name", None), getattr(entity, "last_name", None)]
    name = " ".join(str(p).strip() for p in parts if p)
    return name or str(getattr(entity, "username", None) or "")


def chat_from_entity(entity: Any, chat_id: int) -> TgChat | None:
    """Nhóm/kênh -> TgChat; người dùng, bot, hộp thư riêng của kênh, nhóm đã bị mời ra
    (ChatForbidden/ChannelForbidden) -> None."""
    if entity is None or not hasattr(entity, "title"):
        return None
    if getattr(entity, "monoforum", False) or type(entity).__name__.endswith("Forbidden"):
        return None
    members = getattr(entity, "participants_count", None)
    return TgChat(
        chat_id=int(chat_id),
        title=str(entity.title or "").strip(),
        is_channel=bool(getattr(entity, "broadcast", False)),
        members=members if isinstance(members, int) else None,
        username=str(getattr(entity, "username", None) or ""),
    )


def _message_fields(message: Any) -> tuple[TgMessage, int | None] | None:
    """(tin, id tin được trả lời cần tra) hoặc None nếu không có chữ (ảnh/sticker không
    chú thích, tin hệ thống)."""
    text = (getattr(message, "message", None) or "").strip()
    if not text or getattr(message, "action", None) is not None:
        return None
    sender = getattr(message, "sender", None)
    name = _display_name(sender)
    if getattr(message, "post", False):  # bài kênh: người ký tên (nếu kênh bật) hoặc tên kênh
        name = str(getattr(message, "post_author", None) or "").strip() or name
    sender_id = str(getattr(message, "sender_id", None) or "")
    quote, reply_id = "", None
    header = getattr(message, "reply_to", None)
    if header is not None:
        quote = (getattr(header, "quote_text", None) or "").strip()
        # Tin trong chủ đề (forum) mang reply_to = gốc chủ đề, không phải đang trả lời ai.
        topic_root = getattr(header, "forum_topic", False) and not getattr(
            header, "reply_to_top_id", None
        )
        if not quote and not topic_root:
            reply_id = getattr(header, "reply_to_msg_id", None)
    row = TgMessage(
        sender_id=sender_id,
        sender_name=name or sender_id or "Ẩn danh",
        content=text[:_MAX_TEXT],
        sent_at=message.date,
        quote_text=quote[:_MAX_TEXT],
    )
    return row, reply_id


async def collect_messages(
    messages: AsyncIterable[Any], start: datetime, limit: int, scan_cap: int
) -> tuple[list[TgMessage], bool]:
    """Gom tin (mới -> cũ như Telethon trả) tới khi gặp tin trước ``start``; trả (tin cũ
    trước mới sau, True nếu chạm trần nên còn tin cũ hơn chưa lấy). Tin trả lời được kèm
    chữ của tin gốc nếu tin gốc cũng nằm trong khoảng đã lấy."""
    kept: list[tuple[int, TgMessage, int | None]] = []
    scanned = 0
    truncated = False
    async for message in messages:
        scanned += 1
        if message.date < start:
            break
        if len(kept) >= limit:
            truncated = True
            break
        fields = _message_fields(message)
        if fields is not None:
            kept.append((int(message.id), *fields))
    else:
        truncated = scanned >= scan_cap
    texts = {msg_id: row.content for msg_id, row, _ in kept}
    rows = [
        row._replace(quote_text=texts.get(reply_id, ""))
        if reply_id is not None and not row.quote_text
        else row
        for _, row, reply_id in kept
    ]
    rows.reverse()
    return rows, truncated


# ─── Kết nối (1 client cho cả tiến trình, nối khi cần, ngắt khi rảnh) ────────────────

_client: Any = None
_lock = asyncio.Lock()
_active = 0
_last_used = 0.0
_idle_task: asyncio.Task | None = None


def _new_client() -> Any:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    return TelegramClient(
        StringSession(config.TELEGRAM_USER_SESSION),
        config.TELEGRAM_USER_API_ID,
        config.TELEGRAM_USER_API_HASH,
        receive_updates=False,
        flood_sleep_threshold=_FLOOD_SLEEP_SEC,
        request_retries=2,
        connection_retries=2,
        device_model=_DEVICE,
        entity_cache_limit=MAX_CHATS * 2,
    )


async def _connected() -> Any:
    global _client
    async with _lock:
        if _client is None:
            _client = _new_client()
        if not _client.is_connected():
            await _client.connect()
            if not await _client.is_user_authorized():
                await _client.disconnect()
                raise TelegramUserError(SESSION_EXPIRED)
        return _client


def _friendly(exc: BaseException) -> TelegramUserError:
    from telethon import errors

    if isinstance(exc, errors.FloodWaitError):
        return TelegramUserError(
            f"Telegram yêu cầu chờ {exc.seconds} giây rồi mới đọc tiếp, thử lại sau nhé."
        )
    if isinstance(exc, errors.UnauthorizedError | errors.AuthKeyError):
        return TelegramUserError(SESSION_EXPIRED)
    if isinstance(exc, errors.ChannelPrivateError):
        return TelegramUserError(
            "Tài khoản Telegram không còn đọc được nhóm/kênh này (đã rời, bị mời ra hoặc "
            "nhóm đã bị xoá)."
        )
    if isinstance(exc, errors.UsernameNotOccupiedError | errors.UsernameInvalidError):
        return TelegramUserError("Không có nhóm/kênh công khai nào mang tên này.")
    if isinstance(exc, TimeoutError):
        return TelegramUserError("Telegram phản hồi quá lâu, thử lại sau nhé.")
    if isinstance(exc, OSError):  # ConnectionError và lỗi mạng
        return TelegramUserError("Không kết nối được Telegram, thử lại sau nhé.")
    logger.warning("Đọc Telegram bằng tài khoản chủ bot lỗi.", exc_info=exc)
    return TelegramUserError("Đọc Telegram bị lỗi, thử lại sau nhé.")


@asynccontextmanager
async def _session() -> AsyncIterator[Any]:
    """Client đã kết nối; mọi lỗi (kể cả quá ``_CALL_TIMEOUT_SEC``) thành TelegramUserError."""
    global _active, _last_used
    if not configured():
        raise TelegramUserError(NOT_CONFIGURED)
    _active += 1
    try:
        async with asyncio.timeout(_CALL_TIMEOUT_SEC):
            yield await _connected()
    except TelegramUserError:
        raise
    except Exception as exc:
        raise _friendly(exc) from exc
    finally:
        _active -= 1
        _last_used = time.monotonic()
        _schedule_idle_close()


def _schedule_idle_close() -> None:
    global _idle_task
    if _idle_task is None or _idle_task.done():
        _idle_task = asyncio.get_running_loop().create_task(_idle_close())


async def _idle_close() -> None:
    while True:
        await asyncio.sleep(_IDLE_SEC)
        if _active == 0 and time.monotonic() - _last_used >= _IDLE_SEC:
            break
    await _disconnect()


async def _disconnect() -> None:
    async with _lock:
        if _client is not None and _client.is_connected():
            try:
                await _client.disconnect()
            except Exception:
                logger.warning("Ngắt kết nối Telegram (tài khoản chủ bot) lỗi.", exc_info=True)


async def close() -> None:
    """Lúc tắt bot: huỷ hẹn ngắt và ngắt kết nối ngay."""
    global _idle_task
    task, _idle_task = _idle_task, None
    if task is not None and task is not asyncio.current_task():
        task.cancel()
    await _disconnect()


async def _peer(client: Any, chat_id: int, username: str) -> Any:
    """InputPeer của nhóm/kênh. Sau khi khởi động lại, bộ nhớ đệm entity trống: thử tên
    công khai, rồi nạp danh sách hội thoại 1 lần."""
    try:
        return await client.get_input_entity(chat_id)
    except ValueError:
        pass
    if username:
        return await client.get_input_entity(username)
    await client.get_dialogs(limit=MAX_CHATS)
    try:
        return await client.get_input_entity(chat_id)
    except ValueError:
        raise TelegramUserError(
            "Không thấy nhóm/kênh này trong tài khoản Telegram nữa (đã rời hoặc bị xoá?). "
            "Gõ /nhomtl để xem lại danh sách."
        ) from None


# ─── API cho channels/telegram_groups.py ─────────────────────────────────────────────


async def list_chats() -> tuple[list[TgChat], bool]:
    """(nhóm/kênh tài khoản đang ở, True nếu tài khoản có hơn ``MAX_CHATS`` hội thoại nên
    danh sách có thể thiếu)."""
    async with _session() as client:
        chats: list[TgChat] = []
        scanned = 0
        async for dialog in client.iter_dialogs(limit=MAX_CHATS, ignore_migrated=True):
            scanned += 1
            chat = chat_from_entity(dialog.entity, dialog.id)
            if chat is not None:
                chats.append(chat)
        return chats, scanned >= MAX_CHATS


async def resolve_public(username: str) -> TgChat:
    """Nhóm/kênh công khai theo tên (không cần là thành viên)."""
    from telethon import utils

    async with _session() as client:
        entity = await client.get_entity(username)
        chat = chat_from_entity(entity, utils.get_peer_id(entity))
    if chat is None:
        raise TelegramUserError(f"@{username} là tài khoản người dùng, không phải nhóm/kênh.")
    return chat


async def fetch_messages(
    chat_id: int, username: str, start: datetime, end: datetime, limit: int = MAX_MESSAGES
) -> tuple[list[TgMessage], bool]:
    """Tin có chữ trong [start, end), cũ trước mới sau; True nếu chạm trần ``limit`` (chỉ
    lấy ``limit`` tin gần nhất)."""
    scan_cap = limit * _SCAN_FACTOR
    async with _session() as client:
        peer = await _peer(client, chat_id, username)
        return await collect_messages(
            client.iter_messages(peer, limit=scan_cap, offset_date=end), start, limit, scan_cap
        )
