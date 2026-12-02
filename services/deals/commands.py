"""Lệnh /khuyenmai dùng chung Telegram, Zalo, Zoom (handler mỏng từng kênh gọi ``handle``):

- ``/khuyenmai``: top deal đang có (từ kho, không gọi mạng khi kho còn mới): sản phẩm đang
  giảm sâu (tên, giá sau giảm, % giảm, giá cũ) trước, chương trình đang chạy sau.
- ``/khuyenmai <từ khoá>``: lọc theo tiêu đề (máy lạnh, iphone, vincom...).
- ``/khuyenmai <nguồn|nhóm>``: dmx, tgdd, cholon, nguyenkim, cellphones, hoangha, vincom,
  lotte, gigamall, vanhanh; nhóm "dienmay" | "tttm". Gộp với từ khoá, nơi bán ở đầu hoặc
  cuối: "dmx máy lạnh", "samsung dienmayxanh" (tên viết liền, tên miền đều được).
- ``/khuyenmai on|off|<giờ>|xem``: bản tin khuyến mãi hằng ngày trên kênh đang dùng.
- ``/khuyenmai moi``: gom lại ngay (chủ bot, admin Zalo); ``/khuyenmai nguon``: tình
  trạng từng nguồn.
- ``/khuyenmai theo <từ khoá>`` / ``/khuyenmai theo`` / ``/khuyenmai bo <số|từ khoá>``:
  theo dõi từ khoá, báo ngay khi có deal mới khớp (services/deals/watch.py).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import re
from zoneinfo import ZoneInfo

from core import config
from core import database as db
from core.text_normalize import fold
from core.text_utils import parse_on_off
from services import reply_audience
from services.deals import collect, delivery, rank, watch
from services.deals import format as fmt
from services.deals import sources as src

logger = logging.getLogger(__name__)
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
_LOOKUP_WINDOW = dt.timedelta(days=7)
_LOOKUP_LIMIT = 12
_KEYWORD_LIMIT = 15
_FETCH_LIMIT = 300
_MAX_KEYWORD = 60
_bg_collect: asyncio.Task | None = None


def _status(settings: delivery.DealSettings, you: str) -> str:
    if settings.on:
        return (
            f"🛍️ Bản tin khuyến mãi: ĐANG BẬT, gửi {settings.hour}h mỗi ngày (chỉ khi có deal mới).\n"
            f"Lệnh: /khuyenmai off · /khuyenmai 8 (giờ {delivery.MIN_HOUR}-{delivery.MAX_HOUR}h) · "
            "/khuyenmai xem · /khuyenmai <từ khoá> · /khuyenmai theo <từ khoá>"
        )
    return (
        f"🛍️ Bản tin khuyến mãi: đang tắt. /khuyenmai on để {you} nhận deal mới mỗi sáng "
        f"({config.DEALS_DEFAULT_HOUR}h), /khuyenmai on 8 để chọn giờ."
    )


def _kick_collect() -> bool:
    """Gom ở nền khi kho trống (không bắt người dùng chờ). True = vừa khởi động."""
    global _bg_collect
    if _bg_collect is not None and not _bg_collect.done():
        return False
    _bg_collect = asyncio.create_task(collect.run())
    return True


async def _rows(now: dt.datetime) -> list[dict]:
    return await db.deals_list_recent(last_seen_after=now - _LOOKUP_WINDOW, limit=_FETCH_LIMIT)


async def _lookup(filter_text: str, now: dt.datetime, you: str, me: str) -> str:
    rows = await _rows(now)
    if not rows:
        started = _kick_collect()
        return (
            f"Kho khuyến mãi đang trống, {me} {'vừa bắt đầu' if started else 'đang'} đi gom từ "
            f"các trang, {you} nhắn lại /khuyenmai sau 1-2 phút nha."
        )
    # keyword đã bỏ dấu để so khớp; shown là đúng chữ người dùng gõ để hiện tiêu đề.
    source, group, keyword, shown = src.split_filter(filter_text)
    header = f"🛍️ KHUYẾN MÃI HOT {now:%d/%m}"
    limit = _LOOKUP_LIMIT
    if source is not None:
        keys = {s.key for s in src.sources_for_label(source.label)}
        rows = [r for r in rows if r.get("source") in keys]
        header = f"🛍️ {source.label} - khuyến mãi đang có"
        limit = _KEYWORD_LIMIT
    elif group is not None:
        rows = [r for r in rows if r.get("group_key") == group]
        header = f"🛍️ {src.GROUP_LABELS[group]} - khuyến mãi hot"
        limit = _KEYWORD_LIMIT
    if keyword:
        rows = [r for r in rows if rank.matches(r, keyword)]
        where = (
            f" ở {source.label}" if source else (f" ({src.GROUP_LABELS[group]})" if group else "")
        )
        header = f'🛍️ Khuyến mãi có "{shown[:_MAX_KEYWORD]}"{where}'
        limit = _KEYWORD_LIMIT
    if not rows:
        return (
            f'{me.capitalize()} chưa thấy khuyến mãi nào khớp "{filter_text.strip()[:_MAX_KEYWORD]}" '
            f"trong 7 ngày qua, {you} thử từ khoá khác hoặc /khuyenmai nguon xem các nguồn nha."
        )
    if source is not None:
        chosen = rank.pick_top(rows, now, limit, per_source=limit)
    else:
        chosen = delivery.pick_mixed(rows, now, limit)
    footer = "/khuyenmai <từ khoá> để lọc · /khuyenmai on nhận deal mới mỗi sáng"
    return fmt.render(chosen, now, header=header, footer=footer)


async def _sources_status(now: dt.datetime) -> str:
    health = await collect.health()
    last = await collect.last_run()
    lines = ["🛍️ Nguồn khuyến mãi:"]
    for source in src.enabled_sources():
        bad = health.get(source.key)
        state = "✅"
        if isinstance(bad, dict):
            since = bad.get("since") or ""
            state = f"❌ lỗi từ {since[:10]}"
        lines.append(f"- {source.label} ({source.domain}): {state}")
    if last is not None:
        lines.append(f"Gom lần cuối: {last.astimezone(VN_TZ):%H:%M %d/%m}.")
    else:
        lines.append("Chưa gom lần nào.")
    try:
        lines.append(f"Kho đang có {await db.deals_count_all()} deal.")
    except Exception:
        logger.warning("deals: đếm kho lỗi.", exc_info=True)
    return "\n".join(lines)


async def _collect_now(you: str, me: str) -> str:
    result = await delivery.collect_and_notify()
    parts = [
        f"{me.capitalize()} gom xong trong {result.seconds:.0f}s: {len(result.counts)} nguồn, "
        f"{sum(result.counts.values())} deal, {result.inserted} deal mới."
    ]
    if result.via_tavily:
        parts.append("Dùng Tavily dự phòng: " + ", ".join(result.via_tavily) + ".")
    if result.failed:
        failed = ", ".join(fmt.label(key) for key in result.failed)
        parts.append(f"Nguồn lỗi: {failed}.")
    parts.append(f"{you.capitalize()} gõ /khuyenmai để xem.")
    return " ".join(parts)


async def handle(argument: str, user_id: int, channel: str, is_admin: bool) -> str:
    now = dt.datetime.now(VN_TZ)
    you, me = reply_audience.forms()
    text = " ".join((argument or "").split())
    arg = fold(text)
    toggle = parse_on_off(arg)
    hour_match = re.fullmatch(r"(?:on\s+|bat\s+)?(\d{1,2})\s*(?:h|g|gio|:00)?", arg)
    if arg in {"xem", "thu", "xem thu", "test"}:
        notice = await delivery.build_notice(channel, user_id, now, preview=True)
        return notice or (
            f"Chưa có deal mới từ lần gửi trước, {you} nhắn /khuyenmai để xem deal đang có nha."
        )
    if arg in {"moi", "gom", "cap nhat", "refresh"}:
        if not (config.is_owner_user_id(user_id) or is_admin):
            return f"Gom lại chỉ dành cho chủ bot/admin; {you} nhắn /khuyenmai để xem deal đang có nha."
        return await _collect_now(you, me)
    if arg in {"nguon", "nguon tin", "trang", "status"}:
        return await _sources_status(now)
    watch_match = re.fullmatch(r"(?:theo|theo doi|watch)(?:\s+(.+))?", arg)
    if watch_match:
        keyword = text.split(None, 1)[1] if watch_match.group(1) else ""
        return await (
            watch.add(channel, user_id, keyword) if keyword else watch.listing(channel, user_id)
        )
    unwatch_match = re.fullmatch(r"(?:bo|bo theo doi|xoa theo doi|unwatch)\s+(.+)", arg)
    if unwatch_match:
        return await watch.remove(channel, user_id, text.split(None, 1)[1])
    error = None
    if toggle is not None:
        error = await delivery.set_enabled(channel, user_id, toggle)
    elif hour_match:
        hour = int(hour_match.group(1))
        if not delivery.MIN_HOUR <= hour <= delivery.MAX_HOUR:
            return (
                f"Giờ gửi bản tin khuyến mãi từ {delivery.MIN_HOUR}h tới {delivery.MAX_HOUR}h "
                f"{you} nha."
            )
        error = await delivery.set_enabled(channel, user_id, True, hour)
    elif arg in {"", "hot", "hom nay", "top"}:
        return await _lookup("", now, you, me)
    else:
        return await _lookup(text, now, you, me)
    if error:
        return f"❌ {error}"
    return _status(await delivery.get_settings(channel, user_id), you)
