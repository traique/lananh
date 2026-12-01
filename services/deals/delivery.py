"""Bản tin khuyến mãi hằng ngày (/khuyenmai on [giờ]) và vòng nền gom + gửi.

- Ai nhận: người tự bật trên kênh của mình; cấu hình JSON ở setting
  ``deals:<kênh>:<user_id>`` (services/personal_settings), mặc định không ai nhận.
  Telegram/Zoom chỉ chủ bot; Zalo tối đa DEALS_MAX_MEMBERS người (kể cả controller).
- Nội dung: chỉ deal MỚI (first_seen sau lần gửi trước, lần đầu lấy 48 giờ gần nhất),
  xếp hạng bằng code (services/deals/rank.py), tối đa DEALS_MAX_ITEMS deal, mỗi nguồn
  tối đa 3. Không có deal mới thì KHÔNG gửi gì (vẫn đánh dấu ngày).
- Gửi qua services/notify_hub nguồn ``deals`` (NORMAL, tin tổng hợp: xả ngay ngoài giờ
  yên lặng, trong giờ yên lặng chờ hết giờ); hub tắt thì gửi thẳng như bản tin sáng.
  Mốc ``deals_sent:<kênh>:<user_id>`` ghi giờ gửi (ISO) - mỗi người 1 tin/ngày, khung
  gửi bù CATCHUP_HOURS giờ.
- Vòng nền 15 phút: gom lại khi mốc ``deals:last_collect`` quá DEALS_REFRESH_HOURS giờ
  (chỉ 6h-23h) - gom xong báo người theo dõi từ khoá (services/deals/watch.py) - rồi
  gửi cho người tới giờ.
- Mục "Khuyến mãi mới" trong bản tin sáng cá nhân (/bantin khuyenmai on): đăng ký
  ``morning_brief.register_section("deals", 60)``; đã lên bản tin sáng thì đánh dấu
  đã gửi để 9h không gửi lại cùng deal.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from core import config, memtrim, trace
from core import database as db
from services import morning_brief, personal_settings, reply_audience
from services.deals import collect, rank
from services.deals import format as fmt

logger = logging.getLogger(__name__)

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
CHANNELS = ("telegram", "zalo", "zoom")
SOURCE = "deals"
CATCHUP_HOURS = 3
MIN_HOUR, MAX_HOUR = 6, 22
FIRST_WINDOW = dt.timedelta(hours=48)
MAX_WINDOW = dt.timedelta(days=7)
_POLL_SEC = 15 * 60
BRIEF_ITEMS = 6
BRIEF_CHARS = 1500
_LIST_LIMIT = 200
_FETCH_LIMIT = 300
_notify_callback: Callable[[int, str], Awaitable[None]] | None = None
_task: asyncio.Task | None = None


def set_notify_callback(fn: Callable[[int, str], Awaitable[None]] | None) -> None:
    """Hàm gửi tin Telegram chủ động (bot_app đăng ký, như morning_brief)."""
    global _notify_callback
    _notify_callback = fn


# ─── Cấu hình từng người ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class DealSettings:
    on: bool = False
    hour: int = 9


def parse_settings(raw: str | None) -> DealSettings:
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    hour = data.get("hour")
    if not isinstance(hour, int) or not MIN_HOUR <= hour <= MAX_HOUR:
        hour = config.DEALS_DEFAULT_HOUR
    return DealSettings(on=data.get("on") is True, hour=hour)


def dump_settings(settings: DealSettings) -> str:
    return json.dumps({"on": settings.on, "hour": settings.hour})


async def get_settings(channel: str, user_id: int) -> DealSettings:
    return parse_settings(await db.get_setting(personal_settings.deals_key(channel, user_id)))


async def save_settings(channel: str, user_id: int, settings: DealSettings) -> None:
    await db.set_setting(personal_settings.deals_key(channel, user_id), dump_settings(settings))


@dataclass(frozen=True)
class Target:
    channel: str
    user_id: int
    settings: DealSettings


async def list_targets() -> list[Target]:
    rows: list[tuple[str, str]] = []
    for channel in CHANNELS:
        prefix = f"{personal_settings.DEALS_PREFIX}{channel}:"
        rows.extend(await db.list_settings_with_prefix(prefix, _LIST_LIMIT))
    targets: list[Target] = []
    members = 0
    for key, value in rows:
        parts = key.split(":")
        if len(parts) != 3 or parts[1] not in CHANNELS:
            continue
        try:
            user_id = int(parts[2])
        except ValueError:
            continue
        settings = parse_settings(value)
        if not settings.on:
            continue
        if parts[1] == "zalo":
            members += 1
            if members > config.DEALS_MAX_MEMBERS:
                continue
        targets.append(Target(parts[1], user_id, settings))
    return targets


async def set_enabled(channel: str, user_id: int, on: bool, hour: int | None = None) -> str | None:
    """Bật/tắt (kèm giờ). Trả câu báo lỗi, None nếu đã lưu."""
    if channel not in CHANNELS:
        return "Kênh này chưa hỗ trợ bản tin khuyến mãi."
    if channel in ("telegram", "zoom") and not config.is_owner_user_id(user_id):
        return "Bản tin khuyến mãi trên kênh này chỉ dành cho chủ bot."
    current = await get_settings(channel, user_id)
    if on and channel == "zalo" and not current.on:
        if config.DEALS_MAX_MEMBERS <= 0:
            return "Chủ bot chưa mở bản tin khuyến mãi cho thành viên Zalo."
        others = [t for t in await list_targets() if t.channel == "zalo"]
        if len(others) >= config.DEALS_MAX_MEMBERS:
            you, me = reply_audience.forms()
            return (
                f"Bản tin khuyến mãi đã đủ {config.DEALS_MAX_MEMBERS} người nhận, "
                f"{you} nhờ chủ bot nới giới hạn giúp {me} nha."
            )
    updated = replace(current, on=on, hour=current.hour if hour is None else hour)
    await save_settings(channel, user_id, updated)
    return None


# ─── Nội dung ────────────────────────────────────────────────────────────────


def _as_vn(value: dt.datetime | None) -> dt.datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(VN_TZ)


async def _last_sent(channel: str, user_id: int) -> dt.datetime | None:
    raw = await db.get_setting(personal_settings.deals_sent_key(channel, user_id))
    if not raw:
        return None
    try:
        return _as_vn(dt.datetime.fromisoformat(raw))
    except ValueError:
        return None


async def _mark_sent(channel: str, user_id: int, now: dt.datetime) -> None:
    await db.set_setting(personal_settings.deals_sent_key(channel, user_id), now.isoformat())


async def new_deals(since: dt.datetime | None, now: dt.datetime) -> list[dict]:
    """Deal first_seen sau ``since`` (None = 48 giờ gần nhất; không lùi quá 7 ngày)."""
    floor = now - MAX_WINDOW
    start = since if since is not None else now - FIRST_WINDOW
    start = max(start, floor)
    return await db.deals_list_recent(first_seen_after=start, limit=_FETCH_LIMIT)


def pick_mixed(
    rows: list[dict], now: dt.datetime, limit: int, *, promo_share: float = 0.4
) -> list[dict]:
    """Chọn deal cho 1 tin: sản phẩm đang giảm (ưu tiên, mỗi nguồn tối đa 4) + chương trình
    (khoảng ``promo_share`` của ``limit``, mỗi nguồn tối đa 2); thiếu bên nào thì bù bên kia."""
    products = [r for r in rows if rank.is_product(r)]
    promos = [r for r in rows if not rank.is_product(r)]
    promo_limit = max(1, round(limit * promo_share)) if promos else 0
    chosen_promos = rank.pick_top(promos, now, promo_limit, per_source=2)
    chosen_products = rank.pick_top(products, now, limit - len(chosen_promos), per_source=4)
    if len(chosen_products) + len(chosen_promos) < limit and promos:
        chosen_promos = rank.pick_top(promos, now, limit - len(chosen_products), per_source=2)
    return chosen_products + chosen_promos


async def build_notice(
    channel: str,
    user_id: int,
    now: dt.datetime,
    *,
    address_form: str | None = None,
    preview: bool = False,
    compact: bool = False,
) -> str | None:
    """Tin bản tin khuyến mãi của 1 người; None khi không có deal mới. ``compact``: mục
    trong bản tin sáng (tiêu đề ngắn, ít deal hơn, không chân tin)."""
    since = await _last_sent(channel, user_id)
    rows = await new_deals(since, now)
    chosen = pick_mixed(rows, now, BRIEF_ITEMS if compact else config.DEALS_MAX_ITEMS)
    if not chosen:
        return None
    if compact:
        return fmt.render(chosen, now, header="🛍️ Khuyến mãi mới", max_chars=BRIEF_CHARS)
    you, _me = reply_audience.forms(address_form)
    header = f"🛍️ Khuyến mãi hot {now:%d/%m} {you} ơi"
    footer = "Nhắn /khuyenmai <từ khoá> để lọc (vd /khuyenmai máy lạnh), /khuyenmai off để tắt."
    if preview:
        header = f"🛍️ (Xem thử) {header[2:]}"
    return fmt.render(chosen, now, header=header, footer=footer)


@morning_brief.register_section("deals", 60, timeout=15)
async def _brief_section(ctx: morning_brief.BriefContext) -> str | None:
    """Mục "Khuyến mãi mới" của bản tin sáng cá nhân (/bantin khuyenmai on): cùng mốc "deal
    mới từ lần gửi trước" với bản tin 9h; đã lên bản tin sáng thì hôm đó không gửi riêng."""
    if not getattr(ctx.settings, "deals", False):
        return None
    text = await build_notice(
        ctx.channel, ctx.user_id, ctx.now, address_form=ctx.address_form, compact=True
    )
    if text and not ctx.preview:
        await _mark_sent(ctx.channel, ctx.user_id, ctx.now)
    return text


# ─── Gửi ─────────────────────────────────────────────────────────────────────


def is_due(hour: int, now: dt.datetime) -> bool:
    start = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return start <= now < start + dt.timedelta(hours=CATCHUP_HOURS)


def _zalo_enabled() -> bool:
    import os

    enabled = os.getenv("ZALO_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    return enabled and bool(os.getenv("ZALO_BRIDGE_SECRET", "").strip())


async def _already_sent_today(channel: str, user_id: int, now: dt.datetime) -> bool:
    last = await _last_sent(channel, user_id)
    return last is not None and last.date() == now.date()


async def zalo_users_by_id() -> dict:
    from channels import zalo_users

    return {u.internal_user_id: u for u in await zalo_users.list_users()}


async def send_text(
    channel: str,
    user_id: int,
    text: str,
    now: dt.datetime,
    zalo_user,
    *,
    source: str = SOURCE,
    dedup: str | None = None,
) -> bool:
    """Gửi 1 tin tới đúng kênh: services/notify_hub trước (nguồn ``source``, ``dedup``
    chống gửi đôi), hub tắt/không nhận thì đường thẳng. False = chưa gửi được."""
    from services import notify_hub

    if await notify_hub.offer(channel, user_id, text, source=source, dedup=dedup, now=now):
        return True
    if channel == "telegram":
        if _notify_callback is None:
            return False
        await _notify_callback(user_id, text)
        return True
    if channel == "zoom":
        from channels import zoom

        pairing = await db.zoom_get_pairing()
        if not pairing:
            return False
        await zoom.send_message(to_jid=pairing[0], text=text)
        return True
    if channel == "zalo":
        from channels import zalo_repository
        from channels.zalo_text import to_plain_text

        if zalo_user is None:
            return False
        account_id = await zalo_repository.resolve_active_account_id()
        await zalo_repository.enqueue_outbox(account_id, zalo_user.external_id, to_plain_text(text))
        return True
    return False


async def _send(channel: str, user_id: int, text: str, now: dt.datetime, zalo_user) -> bool:
    return await send_text(
        channel,
        user_id,
        text,
        now,
        zalo_user,
        dedup=f"deals:{channel}:{user_id}:{now.date().isoformat()}",
    )


async def _deliver(target: Target, now: dt.datetime, zalo_map: dict) -> bool:
    channel, user_id = target.channel, target.user_id
    zalo_user = None
    if channel in ("telegram", "zoom"):
        if not config.is_owner_user_id(user_id):
            return False
        if channel == "zoom" and not config.ZOOM_ENABLED:
            return False
    elif channel == "zalo":
        zalo_user = zalo_map.get(user_id)
        if zalo_user is None or not zalo_user.is_active:
            return False
    text = await build_notice(
        channel, user_id, now, address_form=getattr(zalo_user, "address_form", None)
    )
    if text is None:
        await _mark_sent(channel, user_id, now)  # không có deal mới: im lặng, không thử lại
        return False
    if channel == "zalo":
        # Đánh dấu TRƯỚC khi đưa vào outbox (INSERT không idempotent): sập giữa chừng thì
        # mất 1 bản tin, không gửi đôi. Hub nhận thì dedup theo ngày đã chặn gửi đôi.
        await _mark_sent(channel, user_id, now)
        try:
            return await _send(channel, user_id, text, now, zalo_user)
        except Exception:
            logger.warning("deals: đưa bản tin Zalo vào outbox lỗi.", exc_info=True)
            return False
    try:
        sent = await _send(channel, user_id, text, now, None)
    except Exception:
        logger.warning("deals: gửi %s lỗi, thử lại lượt sau.", channel, exc_info=True)
        return False
    if sent:
        await _mark_sent(channel, user_id, now)
    return sent


async def run_due(now: dt.datetime | None = None) -> int:
    """Gửi bản tin cho người tới giờ và hôm nay chưa nhận. Trả số tin đã gửi."""
    now = now or dt.datetime.now(VN_TZ)
    targets = await list_targets()
    zalo_map: dict | None = None
    sent = 0
    for target in targets:
        if not is_due(target.settings.hour, now):
            continue
        if target.channel == "zalo" and not _zalo_enabled():
            continue
        if await _already_sent_today(target.channel, target.user_id, now):
            continue
        try:
            if target.channel == "zalo" and zalo_map is None:
                zalo_map = await zalo_users_by_id()
            if await _deliver(target, now, zalo_map or {}):
                sent += 1
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("deals: lỗi gửi bản tin %s:%s", target.channel, target.user_id)
    if sent:
        memtrim.request("bản tin khuyến mãi")
    return sent


# ─── Vòng nền ────────────────────────────────────────────────────────────────


async def collect_and_notify(now: dt.datetime | None = None) -> collect.CollectResult:
    """Gom mọi nguồn rồi báo người theo dõi từ khoá về deal mới (services/deals/watch)."""
    from services.deals import watch

    now = now or dt.datetime.now(VN_TZ)
    with trace.job("deals_collect"):
        result = await collect.run(now)
    try:
        await watch.notify_new(result.new_rows, now)
    except Exception:
        logger.warning("deals: báo từ khoá theo dõi lỗi.", exc_info=True)
    memtrim.request("gom khuyến mãi")
    return result


async def maybe_collect(now: dt.datetime | None = None) -> collect.CollectResult | None:
    """Gom lại khi tới nhịp DEALS_REFRESH_HOURS (hoặc chưa gom bao giờ)."""
    now = now or dt.datetime.now(VN_TZ)
    last = await collect.last_run()
    if not collect.refresh_due(last, now, config.DEALS_REFRESH_HOURS):
        return None
    return await collect_and_notify(now)


async def tick(now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now(VN_TZ)
    await maybe_collect(now)
    return await run_due(now)


async def _loop() -> None:
    trace.detach()
    while True:
        try:
            with trace.job("deals"):
                await tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("deals: vòng lặp bản tin khuyến mãi lỗi.")
        await asyncio.sleep(_POLL_SEC)


def start() -> None:
    global _task
    if not config.DEALS_ENABLED:
        return
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task is None:
        return
    _task.cancel()
    try:
        await _task
    except asyncio.CancelledError:
        pass
    _task = None
