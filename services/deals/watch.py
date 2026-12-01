"""Theo dõi từ khoá khuyến mãi: ``/khuyenmai theo <từ khoá>`` -> sau mỗi lượt gom, deal
MỚI (lần đầu thấy) có tiêu đề khớp từ khoá được báo ngay cho người đó qua
services/notify_hub nguồn ``deals_watch`` (URGENT: gửi ngay, giờ yên lặng thì giữ tới
sáng). Mỗi người tối đa ``MAX_KEYWORDS`` từ khoá (setting ``deals_watch:<kênh>:<uid>``,
JSON); so khớp bỏ dấu (services/deals/rank.matches). Không AI."""

from __future__ import annotations

import datetime as dt
import json
import logging

from core import config
from core import database as db
from core.text_normalize import fold, nfc
from services import personal_settings, reply_audience
from services.deals import rank
from services.deals import format as fmt

logger = logging.getLogger(__name__)

SOURCE = "deals_watch"
MAX_KEYWORDS = 10
MIN_CHARS, MAX_CHARS = 2, 40
_MAX_PER_NOTICE = 5
_LIST_LIMIT = 200
CHANNELS = ("telegram", "zalo", "zoom")


def _clean(keyword: str) -> str:
    return " ".join(nfc(keyword or "").split())[:MAX_CHARS].strip(" ,.;:\"'")


def parse(raw: str | None) -> list[str]:
    try:
        data = json.loads(raw) if raw else []
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    out: list[str] = []
    for item in data:
        cleaned = _clean(str(item)) if isinstance(item, str) else ""
        if len(cleaned) >= MIN_CHARS and cleaned not in out:
            out.append(cleaned)
    return out[:MAX_KEYWORDS]


async def get(channel: str, user_id: int) -> list[str]:
    return parse(await db.get_setting(personal_settings.deals_watch_key(channel, user_id)))


async def _save(channel: str, user_id: int, keywords: list[str]) -> None:
    await db.set_setting(
        personal_settings.deals_watch_key(channel, user_id),
        json.dumps(keywords[:MAX_KEYWORDS], ensure_ascii=False),
    )


def _listing(keywords: list[str], you: str) -> str:
    if not keywords:
        return (
            f"{you.capitalize()} chưa theo dõi từ khoá nào. Nhắn /khuyenmai theo iphone 17 "
            "để em báo ngay khi có deal mới khớp."
        )
    lines = ["🔔 Từ khoá khuyến mãi đang theo dõi:"]
    lines += [f"{i}. {kw}" for i, kw in enumerate(keywords, 1)]
    lines.append("Bỏ bằng /khuyenmai bo <số hoặc từ khoá>.")
    return "\n".join(lines)


async def add(channel: str, user_id: int, keyword: str) -> str:
    you, me = reply_audience.forms()
    if channel not in CHANNELS:
        return "Kênh này chưa hỗ trợ theo dõi khuyến mãi."
    cleaned = _clean(keyword)
    if len(cleaned) < MIN_CHARS:
        return (
            f"{you.capitalize()} cho {me} từ khoá dài hơn chút nha (vd: /khuyenmai theo máy lạnh)."
        )
    keywords = await get(channel, user_id)
    if fold(cleaned) in {fold(k) for k in keywords}:
        return f"Từ khoá «{cleaned}» đã có trong danh sách rồi {you} ơi.\n" + _listing(
            keywords, you
        )
    if len(keywords) >= MAX_KEYWORDS:
        return f"Tối đa {MAX_KEYWORDS} từ khoá, {you} bỏ bớt bằng /khuyenmai bo <số> nha."
    keywords.append(cleaned)
    await _save(channel, user_id, keywords)
    return f"✅ {me.capitalize()} sẽ báo ngay khi có khuyến mãi mới khớp «{cleaned}».\n" + _listing(
        keywords, you
    )


async def remove(channel: str, user_id: int, which: str) -> str:
    you, _me = reply_audience.forms()
    keywords = await get(channel, user_id)
    target = _clean(which)
    if target.isdigit():
        index = int(target)
        if not 1 <= index <= len(keywords):
            return f"Không có từ khoá số {index}.\n" + _listing(keywords, you)
        removed = keywords.pop(index - 1)
    else:
        match = next((k for k in keywords if fold(k) == fold(target)), None)
        if match is None:
            return f"Không thấy từ khoá «{target}» trong danh sách.\n" + _listing(keywords, you)
        keywords.remove(match)
        removed = match
    await _save(channel, user_id, keywords)
    return f"🗑️ Đã bỏ theo dõi «{removed}».\n" + _listing(keywords, you)


async def listing(channel: str, user_id: int) -> str:
    you, _me = reply_audience.forms()
    return _listing(await get(channel, user_id), you)


async def _watchers() -> list[tuple[str, int, list[str]]]:
    out: list[tuple[str, int, list[str]]] = []
    for channel in CHANNELS:
        prefix = f"{personal_settings.DEALS_WATCH_PREFIX}{channel}:"
        for key, value in await db.list_settings_with_prefix(prefix, _LIST_LIMIT):
            parts = key.split(":")
            try:
                user_id = int(parts[2])
            except (IndexError, ValueError):
                continue
            keywords = parse(value)
            if keywords:
                out.append((channel, user_id, keywords))
    return out


def match_rows(rows: list[dict], keywords: list[str]) -> list[tuple[str, dict]]:
    """[(từ khoá, deal)] - mỗi deal 1 lần, theo từ khoá khớp đầu tiên."""
    out: list[tuple[str, dict]] = []
    for row in rows:
        for keyword in keywords:
            if rank.matches(row, keyword):
                out.append((keyword, row))
                break
    return out


def render(matched: list[tuple[str, dict]], now: dt.datetime, address_form: str | None) -> str:
    you, _me = reply_audience.forms(address_form)
    keywords = list(dict.fromkeys(kw for kw, _ in matched))
    header = f"🔔 Có khuyến mãi mới khớp từ khoá {you} theo dõi ({', '.join(keywords)}):"
    rows = [row for _, row in matched[:_MAX_PER_NOTICE]]
    text = fmt.render(rows, now, header=header, footer="/khuyenmai theo để xem/bỏ từ khoá.")
    return text


async def notify_new(rows: list[dict], now: dt.datetime) -> int:
    """Báo người theo dõi về deal mới của lượt gom vừa xong. Trả số tin đã gửi."""
    if not rows:
        return 0
    from services.deals import delivery

    try:
        watchers = await _watchers()
    except Exception:
        logger.warning("deals.watch: không đọc được danh sách theo dõi.", exc_info=True)
        return 0
    if not watchers:
        return 0
    zalo_map: dict | None = None
    sent = 0
    for channel, user_id, keywords in watchers:
        matched = match_rows(rows, keywords)
        if not matched:
            continue
        if channel in ("telegram", "zoom") and not config.is_owner_user_id(user_id):
            continue
        zalo_user = None
        if channel == "zalo":
            if zalo_map is None:
                zalo_map = await delivery.zalo_users_by_id()
            zalo_user = zalo_map.get(user_id)
            if zalo_user is None or not zalo_user.is_active:
                continue
        text = render(matched, now, getattr(zalo_user, "address_form", None))
        keys = ",".join(sorted(str(row.get("url_key")) for _, row in matched))[:400]
        dedup = f"deals_watch:{channel}:{user_id}:{hash(keys) & 0xFFFFFFFF:08x}"
        try:
            if await delivery.send_text(
                channel, user_id, text, now, zalo_user, source=SOURCE, dedup=dedup
            ):
                sent += 1
        except Exception:
            logger.warning("deals.watch: gửi %s:%s lỗi.", channel, user_id, exc_info=True)
    return sent
