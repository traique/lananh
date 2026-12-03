"""Lệnh Telegram cho nhóm/kênh Telegram chủ bot theo dõi (/nhomtl, /themnhomtl,
/xoanhomtl, /dangnoitl, /tongkettl). Cùng dispatcher với Zalo/Zoom
(channels/telegram_groups.py); handler ở đây chỉ ghép lại câu lệnh rồi chuyển tiếp."""

from telegram import Update
from telegram.ext import ContextTypes

from channels import telegram_groups
from handlers import common

_COMMANDS = ("nhomtl", "themnhomtl", "xoanhomtl", "dangnoitl", "tongkettl")


def _make_handler(command: str):
    @common.restricted
    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
        text = f"/{command} {common.extract_arg(context)}".strip()
        result = await telegram_groups.maybe_handle(text)
        for message_text in result.messages if result else ["Lệnh chưa được hỗ trợ."]:
            await common.reply_long_text(update.message, message_text)

    handler.__name__ = f"{command}_cmd"
    handler.__qualname__ = handler.__name__
    handler.__doc__ = f"Telegram /{command} -> channels.telegram_groups (chung với Zalo/Zoom)."
    return handler


COMMAND_HANDLERS = {name: _make_handler(name) for name in _COMMANDS}
globals().update({f"{name}_cmd": fn for name, fn in COMMAND_HANDLERS.items()})
