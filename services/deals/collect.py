"""Gom khuyến mãi từ các nguồn (services/deals/sources.py) vào bảng ``deals``.

Chạy TUẦN TỰ từng nguồn (RAM 512 MB): tải body có trần byte qua client HTTP dùng chung,
bóc link + tiêu đề (parsers), lọc + chấm điểm (rank), upsert theo url_key (giữ
first_seen). Nguồn ``html`` lỗi thì thử Jina Reader cùng URL; vẫn lỗi (hoặc nguồn
``jina``/``rss`` lỗi) thì dùng Tavily (topic=news, giới hạn domain của nguồn) nếu còn
ngân sách DEALS_TAVILY_MAX_PER_DAY lượt/ngày. Nguồn lỗi liên tục quá
DEALS_SOURCE_DEAD_DAYS ngày thì báo chủ bot 1 lần (setting ``deals:source_health``).

Nhịp gom do services/deals/delivery.py quyết (DEALS_REFRESH_HOURS); ``run()`` có khoá
để /khuyenmai moi và vòng nền không chạy chồng.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import time
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

import httpx

from core import alerts
from core import database as db
from core.envutil import env_int
from services import http_client
from services.deals import parsers, rank
from services.deals import sources as src
from services.deals.parsers import Candidate, Product
from services.deals.sources import ITEMS_PRODUCT, KIND_JINA, KIND_RSS, Source

logger = logging.getLogger(__name__)
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

LAST_RUN_KEY = "deals:last_collect"
HEALTH_KEY = "deals:source_health"
TAVILY_KEY = "deals:tavily_budget"
JINA_BASE = "https://r.jina.ai/"

_MAX_BYTES = 1024 * 1024
_SOURCE_TIMEOUT_SEC = 30.0
_HTTP_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9",
}
_JINA_HEADERS = {"X-Return-Format": "markdown", "Accept": "text/plain"}
_ANTIBOT_MARKERS = (
    "Performing security verification",
    "Just a moment",
    "Enable JavaScript and cookies",
)
_MIN_ITEMS = 1
_MAX_ITEM_AGE = dt.timedelta(days=60)
_lock = asyncio.Lock()


class SourceError(RuntimeError):
    """1 nguồn không đọc được (HTTP, parse, không có mục nào)."""


@dataclass
class CollectResult:
    started: dt.datetime
    counts: dict[str, int] = field(default_factory=dict)  # nguồn -> số deal gom được
    inserted: int = 0
    failed: dict[str, str] = field(default_factory=dict)  # nguồn -> lỗi ngắn
    via_tavily: list[str] = field(default_factory=list)
    new_rows: list[dict] = field(default_factory=list)  # deal lần đầu thấy ở lượt này
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        return bool(self.counts)


def dead_days() -> int:
    return env_int("DEALS_SOURCE_DEAD_DAYS", 3, 1, 30)


def tavily_max_per_day() -> int:
    return env_int("DEALS_TAVILY_MAX_PER_DAY", 4, 0, 100)


async def fetch_bytes(
    url: str, headers: dict[str, str] | None = None, *, max_bytes: int = _MAX_BYTES
) -> bytes:
    """Tải body (stream, dừng khi vượt trần byte) qua client HTTP dùng chung."""
    client = http_client.get_client()
    merged = {**_HEADERS, **(headers or {})}
    async with client.stream(
        "GET", url, headers=merged, timeout=_HTTP_TIMEOUT, follow_redirects=True
    ) as response:
        if response.status_code != 200:
            raise SourceError(f"HTTP {response.status_code}")
        chunks: list[bytes] = []
        size = 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > max_bytes:
                raise SourceError(f"phản hồi quá lớn (> {max_bytes // 1024} KB)")
            chunks.append(chunk)
    body = b"".join(chunks)
    head = body[:4096].decode("utf-8", "replace")
    if any(marker in head for marker in _ANTIBOT_MARKERS):
        raise SourceError("trang chặn bot (challenge page)")
    return body


async def fetch_jina(url: str) -> bytes:
    return await fetch_bytes(f"{JINA_BASE}{url}", _JINA_HEADERS)


async def _read_products(source: Source) -> tuple[list[Product], str]:
    """Nguồn sản phẩm (flash sale): markdown Jina trước, trực tiếp sau (HTML cũng đi qua
    bộ đọc markdown - chỉ ra sản phẩm khi trang render sẵn giá)."""
    errors: list[str] = []
    for how in ("jina", "html"):
        try:
            body = await (fetch_jina(source.url) if how == "jina" else fetch_bytes(source.url))
            products = parsers.extract_products(source, body)
            if not products:
                raise SourceError("không thấy sản phẩm có giá cũ/% giảm (trang đổi cấu trúc?)")
            return products, how
        except (SourceError, httpx.HTTPError, ValueError, TimeoutError) as exc:
            errors.append(f"{how}: {type(exc).__name__}: {exc}"[:160])
            logger.info("deals: nguồn %s đọc kiểu %s lỗi: %s", source.key, how, exc)
    raise SourceError("; ".join(errors) or "không đọc được")


async def _read_source(source: Source) -> tuple[list[Candidate], str]:
    """(ứng viên, cách đọc) của 1 nguồn; raise SourceError khi mọi cách đều lỗi."""
    # Như services/article_reader: thử cả 2 đường (trực tiếp và Jina Reader) theo thứ tự
    # hợp với nguồn - IP Render có thể bị chặn ở trang này nhưng không ở trang kia.
    attempts: list[tuple[str, str]] = []
    if source.kind == KIND_RSS:
        attempts.append(("rss", "rss"))
    elif source.kind == KIND_JINA:
        attempts.extend([("jina", "markdown"), ("html", "html")])
    else:
        attempts.extend([("html", "html"), ("jina", "markdown")])
    errors: list[str] = []
    for how, fmt in attempts:
        try:
            body = await (fetch_jina(source.url) if how == "jina" else fetch_bytes(source.url))
            items = parsers.extract(source, body, fmt)
            if len(items) < _MIN_ITEMS:
                raise SourceError("không thấy mục khuyến mãi nào (trang đổi cấu trúc?)")
            return items, how
        except (SourceError, httpx.HTTPError, ValueError, TimeoutError) as exc:
            errors.append(f"{how}: {type(exc).__name__}: {exc}"[:160])
            logger.info("deals: nguồn %s đọc kiểu %s lỗi: %s", source.key, how, exc)
    raise SourceError("; ".join(errors) or "không đọc được")


# ─── Tavily dự phòng (có trần theo ngày) ─────────────────────────────────────


async def _tavily_budget_take(now: dt.datetime) -> bool:
    cap = tavily_max_per_day()
    if cap <= 0:
        return False
    today = now.astimezone(VN_TZ).date().isoformat()
    try:
        raw = await db.get_setting(TAVILY_KEY)
        data = json.loads(raw) if raw else {}
    except Exception:
        data = {}
    if not isinstance(data, dict) or data.get("date") != today:
        data = {"date": today, "used": 0}
    if int(data.get("used") or 0) >= cap:
        return False
    data["used"] = int(data.get("used") or 0) + 1
    try:
        await db.set_setting(TAVILY_KEY, json.dumps(data))
    except Exception:
        logger.warning("deals: không ghi được ngân sách Tavily.", exc_info=True)
    return True


async def _tavily_fallback(source: Source, now: dt.datetime) -> list[Candidate]:
    from ai import tavily_client

    if not await tavily_client.get_enabled() or not await _tavily_budget_take(now):
        return []
    query = f"khuyến mãi {source.label} tháng {now.month}/{now.year}"
    response = await tavily_client.search_results(
        query,
        5,
        topic="news",
        time_range="week",
        include_domains=[source.domain],
    )
    out: list[Candidate] = []
    for item in response.results:
        if not item.url or not item.title:
            continue
        published = None
        if item.published_date:
            try:
                published = dt.datetime.fromisoformat(str(item.published_date)[:19])
                if published.tzinfo is None:
                    published = published.replace(tzinfo=dt.timezone.utc)
            except ValueError:
                published = None
        out.append(Candidate(item.url, item.title, (item.content or "")[:240], published))
    return out


# ─── Sức khoẻ nguồn ──────────────────────────────────────────────────────────


async def _load_health() -> dict:
    try:
        raw = await db.get_setting(HEALTH_KEY)
        data = json.loads(raw) if raw else {}
        return data if isinstance(data, dict) else {}
    except Exception:
        logger.warning("deals: không đọc được sức khoẻ nguồn.", exc_info=True)
        return {}


async def _track_health(result: CollectResult, now: dt.datetime) -> None:
    state = await _load_health()
    new_state: dict = {}
    for source in src.enabled_sources():
        if source.key in result.failed:
            entry = state.get(source.key) if isinstance(state.get(source.key), dict) else {}
            since_raw = entry.get("since") if entry else None
            try:
                since = dt.datetime.fromisoformat(since_raw) if since_raw else now
            except ValueError:
                since = now
            alerted = bool(entry.get("alerted")) if entry else False
            days = (now - since).days
            if days >= dead_days() and not alerted:
                alerts.send(
                    f"⚠️ Nguồn khuyến mãi {source.label} ({source.domain}) lỗi {days} ngày "
                    f"liền: {result.failed[source.key][:120]}. Trang có thể đã đổi cấu trúc "
                    "hoặc chặn bot - xem services/deals/sources.py, tắt bằng DEALS_SOURCES.",
                    key=f"deals:dead:{source.key}",
                    cooldown=24 * 3600,
                )
                alerted = True
            new_state[source.key] = {"since": since.isoformat(), "alerted": alerted}
    if new_state != state:
        try:
            await db.set_setting(HEALTH_KEY, json.dumps(new_state, ensure_ascii=False))
        except Exception:
            logger.warning("deals: không ghi được sức khoẻ nguồn.", exc_info=True)


async def health() -> dict:
    """Nguồn đang lỗi -> {"since": iso, "alerted": bool} (cho /khuyenmai nguon)."""
    return await _load_health()


# ─── Gom ─────────────────────────────────────────────────────────────────────


def _rows(source: Source, items: list[Candidate], now: dt.datetime) -> list[dict]:
    from core import urls

    rows: list[dict] = []
    for item in items:
        if not rank.is_promo(item.title, source) or rank.is_stale(item.title, now):
            continue
        if item.published is not None and now - item.published > _MAX_ITEM_AGE:
            continue  # feed còn giữ bài cũ cả năm (Lotte): bỏ bài đăng quá lâu
        rows.append(
            {
                "source": source.key,
                "group_key": source.group,
                "url_key": urls.url_key(item.url),
                "url": item.url,
                "title": item.title,
                "summary": item.summary,
                "discount_pct": rank.discount_pct(item.title),
                "score": rank.base_score(item, source),
                "published_at": item.published,
                "kind": "promo",
            }
        )
    return rows


def _product_rows(source: Source, products: list[Product]) -> list[dict]:
    from core import urls

    return [
        {
            "source": source.key,
            "group_key": source.group,
            "url_key": urls.url_key(p.url),
            "url": p.url,
            "title": p.name,
            "summary": "",
            "discount_pct": p.pct,
            "score": rank.product_score(p.pct, p.old_price - p.price),
            "published_at": None,
            "kind": "product",
            "price": p.price,
            "old_price": p.old_price,
        }
        for p in products
    ]


async def collect_source(source: Source, now: dt.datetime) -> tuple[list[dict], str]:
    """(dòng để upsert, cách đọc) - raise SourceError khi không đọc được."""
    if source.items == ITEMS_PRODUCT:
        products, how = await asyncio.wait_for(_read_products(source), _SOURCE_TIMEOUT_SEC)
        return _product_rows(source, products), how
    items, how = await asyncio.wait_for(_read_source(source), _SOURCE_TIMEOUT_SEC)
    return _rows(source, items, now), how


async def run(now: dt.datetime | None = None) -> CollectResult:
    """Gom mọi nguồn đang bật, ghi DB, ghi mốc ``deals:last_collect``. Không raise."""
    now = now or dt.datetime.now(VN_TZ)
    result = CollectResult(started=now)
    started = time.monotonic()
    async with _lock:
        for source in src.enabled_sources():
            rows: list[dict] = []
            how = ""
            try:
                rows, how = await collect_source(source, now)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                result.failed[source.key] = f"{type(exc).__name__}: {exc}"[:200]
                if source.items == ITEMS_PRODUCT:
                    continue  # Tavily không có giá từng món: nguồn sản phẩm lỗi thì bỏ lượt
                try:
                    fallback = await asyncio.wait_for(_tavily_fallback(source, now), 25)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.warning("deals: Tavily dự phòng cho %s lỗi.", source.key, exc_info=True)
                    fallback = []
                rows = _rows(source, fallback, now)
                if rows:
                    how = "tavily"
                    result.via_tavily.append(source.key)
            if not rows:
                continue
            try:
                new_keys = set(await db.deals_upsert(rows, now))
                result.inserted += len(new_keys)
                result.new_rows.extend(
                    {**row, "first_seen": now} for row in rows if row["url_key"] in new_keys
                )
            except Exception:
                logger.warning("deals: ghi DB nguồn %s lỗi.", source.key, exc_info=True)
                result.failed.setdefault(source.key, "ghi DB lỗi")
                continue
            result.counts[source.key] = len(rows)
            if how == "tavily":
                result.failed.pop(source.key, None)
            logger.info("deals: %s -> %d deal (%s)", source.key, len(rows), how)
        result.seconds = time.monotonic() - started
        try:
            await _track_health(result, now)
            if result.ok:
                await db.set_setting(LAST_RUN_KEY, now.isoformat())
        except Exception:
            logger.warning("deals: ghi mốc gom lỗi.", exc_info=True)
    logger.info(
        "deals: gom xong %d nguồn, %d deal mới, %d nguồn lỗi, %.0fs",
        len(result.counts),
        result.inserted,
        len(result.failed),
        result.seconds,
    )
    return result


async def last_run() -> dt.datetime | None:
    try:
        raw = await db.get_setting(LAST_RUN_KEY)
        return dt.datetime.fromisoformat(raw) if raw else None
    except Exception:
        return None


def refresh_due(last: dt.datetime | None, now: dt.datetime, hours: float) -> bool:
    """Tới lúc gom lại: chưa gom bao giờ, hoặc đã quá ``hours`` giờ; chỉ 6h-23h giờ VN."""
    local = now.astimezone(VN_TZ)
    if not 6 <= local.hour <= 23 and last is not None:
        return False
    return last is None or now - last >= dt.timedelta(hours=hours)
