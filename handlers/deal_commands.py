"""Lệnh Telegram /khuyenmai: handler mỏng, gọi services/deals (dùng chung Zalo/Zoom)."""

from telegram import Update
from telegram.ext import ContextTypes

from handlers import common
from services import deals


@common.restricted
async def khuyenmai_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
    text = await deals.handle(
        common.extract_arg(context), update.effective_user.id, "telegram", is_admin=True
    )
    await common.reply_long_text(update.message, text)
