"""Lệnh nhóm/kênh Telegram chủ bot theo dõi - dùng chung cho Telegram, Zalo và Zoom (như
channels/group_commands.py cho nhóm Zalo), CHỈ chủ bot vì đây là nội dung nhóm Telegram
riêng của chủ bot:

- /nhomtl [từ khoá]: nhóm/kênh tài khoản Telegram đang ở, đánh số, ✅ đang theo dõi;
- /themnhomtl <số|@kênh|chat_id> [tên-gợi-nhớ]: theo dõi (kênh công khai chưa tham gia
  thì dùng @tên);
- /xoanhomtl <tên|chat_id>: bỏ theo dõi;
- /dangnoitl <tên>: nguyên văn tin hôm nay;
- /tongkettl <tên> [24h|7d|homnay|homqua]: tổng kết bằng AI (cùng khung với /tongket).

Telegram gọi ``maybe_handle()`` (handlers/telegram_group_commands.py - bot Telegram đã chỉ
nhận chủ bot); Zalo/Zoom gọi ``maybe_handle_for()`` qua services/channel_dispatch.py: người
không phải chủ bot nhận None và bảng lệnh Zalo/Zoom trả "Lệnh này chỉ dành cho chủ bot.".
Tin nhắn đọc thẳng từ Telegram lúc gõ lệnh (channels/telegram_user.py), không lưu DB.
"""

from __future__ import annotations

import json
import logging
import re
import time

import asyncpg

from channels import telegram_group_repository as repo
from channels import telegram_user
from channels.zalo_group_list import default_alias
from channels.zalo_summary import discussion_parts, resolve_window, summarize_rows
from core import database as db
from core.text_normalize import fold
from services import reply_audience
from services.channel_result import ChannelResult

logger = logging.getLogger(__name__)

COMMANDS = frozenset({"/nhomtl", "/themnhomtl", "/xoanhomtl", "/dangnoitl", "/tongkettl"})

_PICK_KEY = "telegram:group_pick"
_PICK_TTL_SEC = 60 * 60
_INDEX_RE = re.compile(r"\d{1,3}")
_CHAT_ID_RE = re.compile(r"-\d+|\d{4,}")  # số âm luôn là ID; số dương 1-3 chữ số là số thứ tự
_WINDOWS = ("24h", "7d", "homnay", "homqua")
_MAX_ALIAS = 100
_UNNAMED = "(không rõ tên)"
_SOURCE = "tin nhắn nhóm Telegram"


class _Reply(Exception):
    """Câu trả lời sớm (cú pháp sai, không tìm thấy...); ``str(exc)`` là câu báo."""


def command_of(text: str) -> str:
    """Tên lệnh chữ thường, bỏ "@tên_bot": /NhomTL@bot abc -> /nhomtl."""
    stripped = text.strip()
    return stripped.split(maxsplit=1)[0].lower().split("@", 1)[0] if stripped else ""


async def maybe_handle_for(user_id: int, text: str) -> ChannelResult | None:
    """Zalo/Zoom: chỉ chủ bot (Zoom: ALLOWED_USER_ID; Zalo: tài khoản controller, qua
    reply_audience của lượt). Không phải lệnh này hoặc không phải chủ bot -> None."""
    if command_of(text) not in COMMANDS or not await reply_audience.is_owner(user_id):
        return None
    return await maybe_handle(text)


async def maybe_handle(text: str) -> ChannelResult | None:
    command = command_of(text)
    if command not in COMMANDS:
        return None
    parts = text.strip().split(maxsplit=1)
    argument = parts[1].strip() if len(parts) == 2 else ""
    try:
        return ChannelResult(await _HANDLERS[command](argument))
    except (_Reply, telegram_user.TelegramUserError) as exc:
        return ChannelResult([str(exc)])


# ─── Danh sách chọn theo số (/nhomtl rồi /themnhomtl <số>) ──────────────────────────


async def _save_pick(chats: list[telegram_user.TgChat]) -> None:
    payload = {
        "at": time.time(),
        "chats": [[c.chat_id, c.title, c.username, c.is_channel] for c in chats],
    }
    try:
        await db.set_setting(_PICK_KEY, json.dumps(payload, ensure_ascii=False))
    except Exception:
        logger.warning("Không lưu được danh sách /nhomtl để chọn theo số.", exc_info=True)


async def _load_pick() -> list[telegram_user.TgChat] | None:
    try:
        data = json.loads(await db.get_setting(_PICK_KEY) or "null")
    except Exception:
        logger.warning("Không đọc được danh sách /nhomtl đã lưu.", exc_info=True)
        return None
    if not isinstance(data, dict) or not isinstance(data.get("chats"), list):
        return None
    saved_at = data.get("at")
    if not isinstance(saved_at, int | float) or time.time() - saved_at > _PICK_TTL_SEC:
        return None
    return [
        telegram_user.TgChat(int(row[0]), str(row[1]), bool(row[3]), None, str(row[2]))
        for row in data["chats"]
        if isinstance(row, list) and len(row) == 4
    ]


async def _pick(token: str) -> telegram_user.TgChat:
    """Nhóm/kênh theo số thứ tự /nhomtl, @tên công khai hoặc chat_id."""
    if _INDEX_RE.fullmatch(token):
        picked = await _load_pick()
        if not picked:
            raise _Reply(
                f"Số {token} là số thứ tự trong danh sách /nhomtl. Gõ /nhomtl để xem danh "
                f"sách (dùng được {_PICK_TTL_SEC // 60} phút) rồi chọn số."
            )
        index = int(token)
        if not 1 <= index <= len(picked):
            raise _Reply(
                f"Danh sách /nhomtl gần nhất chỉ có {len(picked)} nhóm/kênh "
                f"(số 1 đến {len(picked)})."
            )
        return picked[index - 1]
    username = telegram_user.parse_username(token)
    if username:
        return await telegram_user.resolve_public(username)
    if _CHAT_ID_RE.fullmatch(token):
        chats, _ = await telegram_user.list_chats()
        for chat in chats:
            if chat.chat_id == int(token):
                return chat
        raise _Reply(
            f"Tài khoản Telegram không ở nhóm/kênh nào có ID {token}. Gõ /nhomtl để chọn theo số."
        )
    raise _Reply("Chọn nhóm/kênh theo số trong /nhomtl, theo @tên công khai hoặc theo ID.")


# ─── Lệnh ────────────────────────────────────────────────────────────────────────


def _kind(is_channel: bool) -> str:
    return "kênh" if is_channel else "nhóm"


def _followed_line(groups: list[repo.TgGroup]) -> str:
    if not groups:
        return "Chưa theo dõi nhóm/kênh Telegram nào: gõ /nhomtl rồi /themnhomtl <số>."
    return "Đang theo dõi: " + ", ".join(g.alias for g in groups)


async def _list(keyword: str) -> list[str]:
    followed = await repo.list_groups()
    try:
        chats, partial = await telegram_user.list_chats()
    except telegram_user.TelegramUserError as exc:
        return [f"{exc}\n\n{_followed_line(followed)}"]
    if not chats:
        return ["Tài khoản Telegram chưa ở nhóm/kênh nào.\n" + _followed_line(followed)]
    # Số đánh theo TOÀN BỘ danh sách sắp theo tên; lọc vẫn giữ số gốc (như /nhomzalo).
    chats.sort(key=lambda c: (not c.title, fold(c.title), c.chat_id))
    needle = fold(keyword)
    numbered = list(enumerate(chats, 1))
    shown = (
        [(n, c) for n, c in numbered if needle in fold(c.title) or needle in c.username.lower()]
        if needle
        else numbered
    )
    if not shown:
        return [f"Không có nhóm/kênh nào tên chứa “{keyword}”. Gõ /nhomtl để xem tất cả."]
    await _save_pick(chats)

    aliases = {g.chat_id: g.alias for g in followed}
    if needle:
        lines = [f"✈️ Nhóm/kênh Telegram tên chứa “{keyword}” ({len(shown)}/{len(chats)}):"]
    else:
        lines = [f"✈️ Nhóm/kênh tài khoản Telegram đang ở ({len(chats)}):"]
    for number, chat in shown:
        icon = "📢" if chat.is_channel else "👥"
        members = f" · {chat.members} người" if chat.members is not None else ""
        handle = f" · @{chat.username}" if chat.username else ""
        mark = f" ✅ {aliases[chat.chat_id]}" if chat.chat_id in aliases else ""
        lines.append(f"{number}. {icon} {chat.title or _UNNAMED}{members}{handle}{mark}")
    if partial:
        lines.append(
            f"⚠️ Tài khoản có hơn {telegram_user.MAX_CHATS} hội thoại, danh sách chỉ xét "
            f"{telegram_user.MAX_CHATS} hội thoại gần nhất."
        )
    listed = {c.chat_id for c in chats}
    outside = [g.alias for g in followed if g.chat_id not in listed]
    if outside:
        lines.append("Đang theo dõi thêm (kênh công khai chưa tham gia...): " + ", ".join(outside))
    lines.append(
        "👥 nhóm · 📢 kênh · ✅ đang theo dõi\n"
        "➕ /themnhomtl <số> [tên-gợi-nhớ] — theo dõi; kênh công khai chưa tham gia: "
        "/themnhomtl @tên\n"
        "💬 /dangnoitl <tên> — nguyên văn hôm nay · 📋 /tongkettl <tên> — tổng kết\n"
        f"Số thứ tự dùng được trong {_PICK_TTL_SEC // 60} phút. Lọc: /nhomtl <từ khoá>"
    )
    return ["\n".join(lines)]


async def _add(argument: str) -> list[str]:
    parts = argument.split(maxsplit=1)
    if not parts:
        raise _Reply("Cú pháp: /themnhomtl <số|@tên|ID> [tên-gợi-nhớ] — số thứ tự lấy từ /nhomtl.")
    chat = await _pick(parts[0])
    alias = parts[1].strip().lower() if len(parts) == 2 else ""
    if not alias:
        existing = await repo.resolve_group(str(chat.chat_id))
        if existing is not None:
            raise _Reply(
                f"{_kind(chat.is_channel).capitalize()} này đã được theo dõi với tên "
                f"“{existing.alias}”."
            )
        alias = default_alias(chat.title, str(chat.chat_id))
    if len(alias) > _MAX_ALIAS:
        raise _Reply(f"Tên gợi nhớ dài quá (tối đa {_MAX_ALIAS} ký tự).")
    try:
        await repo.add_group(chat.chat_id, alias, chat.title, chat.username, chat.is_channel)
    except asyncpg.UniqueViolationError:
        raise _Reply(f"Tên gợi nhớ “{alias}” đang dùng cho nhóm/kênh khác.") from None
    return [
        f"✅ Đã theo dõi {_kind(chat.is_channel)} {chat.title or chat.chat_id} với tên "
        f"“{alias}”.\nXem: /dangnoitl {alias} · Tổng kết: /tongkettl {alias}"
    ]


async def _remove(argument: str) -> list[str]:
    if not argument:
        raise _Reply(
            "Cú pháp: /xoanhomtl <tên-gợi-nhớ|ID>\n" + _followed_line(await repo.list_groups())
        )
    removed = await repo.remove_group(argument)
    if removed is None:
        raise _Reply(f"Không có “{argument}” trong nhóm/kênh Telegram đang theo dõi.")
    return [f"✅ Đã ngừng theo dõi {_kind(removed.is_channel)} {removed.alias}."]


async def _target(argument: str, usage: str) -> repo.TgGroup:
    if not argument:
        raise _Reply(f"Cú pháp: {usage}\n{_followed_line(await repo.list_groups())}")
    group = await repo.resolve_group(argument)
    if group is None:
        raise _Reply(
            f"Không có “{argument}” trong nhóm/kênh Telegram đang theo dõi.\n"
            + _followed_line(await repo.list_groups())
        )
    return group


def _truncated_note(truncated: bool) -> str:
    if not truncated:
        return ""
    return f"⚠️ Nhiều tin quá, chỉ đọc {telegram_user.MAX_MESSAGES} tin gần nhất."


async def _discussion(argument: str) -> list[str]:
    group = await _target(argument, "/dangnoitl <tên> — nguyên văn tin hôm nay")
    start, end = resolve_window("homnay")
    rows, truncated = await telegram_user.fetch_messages(group.chat_id, group.username, start, end)
    return discussion_parts(group.alias, rows, start, _truncated_note(truncated))


async def _summary(argument: str) -> list[str]:
    tokens = argument.split()
    spec = "24h"
    if len(tokens) > 1 and tokens[-1].lower() in _WINDOWS:
        spec = tokens.pop().lower()
    group = await _target(" ".join(tokens), "/tongkettl <tên> [24h|7d|homnay|homqua]")
    start, end = resolve_window(spec)
    rows, truncated = await telegram_user.fetch_messages(group.chat_id, group.username, start, end)
    note = _truncated_note(truncated)
    return [await summarize_rows(group.alias, rows, start, end, source=_SOURCE, note=note)]


_HANDLERS = {
    "/nhomtl": _list,
    "/themnhomtl": _add,
    "/xoanhomtl": _remove,
    "/dangnoitl": _discussion,
    "/tongkettl": _summary,
}
