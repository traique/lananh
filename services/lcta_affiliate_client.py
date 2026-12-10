"""Gọi API tạo link Shopee affiliate của web lcta (``/fb_link <post_id> auto``).

Web lcta (``LCTA_API_URL``, mặc định https://lcta.pages.dev) tạo link affiliate
bằng chính Affiliate ID của chủ bot. Bot chỉ gửi link Shopee gốc theo lô và lấy
về ``affiliate_url`` (dạng ``https://s.shopee.vn/an_redir?...``) để lưu vào kho
``shopee_affiliate_links`` như khi chủ bot nhập tay.

Quy ước:

- Key đọc từ ``LCTA_API_KEY`` ngay lúc gọi, gửi trong header ``x-api-key``;
  không ghi key ra log, không hardcode. Thiếu key = tính năng tắt, không gọi mạng.
- Mọi lỗi (mạng, hết giờ, 401, JSON lạ) đều gom vào ``LinkResult.errors`` thay vì
  ném ra: lệnh duyệt bài không bao giờ bị treo hay vỡ vì lcta.
- API chống trùng (gọi lại cùng link trả ``deduped: true`` với mã cũ) nên gọi lặp
  là an toàn.
- Không import ``handlers/`` (layering).
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from typing import Any

import httpx

from services import http_client

logger = logging.getLogger(__name__)

DEFAULT_API_URL = "https://lcta.pages.dev"
CREATE_PATH = "/api/bot/create"
# API nhận tối đa 10 link một lượt.
BATCH_SIZE = 10
# Hạn chót cho CẢ lệnh (mọi lô cộng lại): không được treo luồng duyệt bài.
TOTAL_TIMEOUT_SEC = 25.0
_REQUEST_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
# Các khoá có thể bọc mảng kết quả khi API trả object thay vì mảng ở gốc.
_LIST_KEYS = ("results", "items", "data", "links")
_SOURCE_KEYS = ("url", "source_url", "origin_url", "input")

DISABLED_REASON = "chưa cấu hình LCTA_API_KEY"


@dataclass
class LinkResult:
    """Kết quả một lượt tạo link: ``created`` link gốc -> affiliate_url,
    ``errors`` (link gốc, lý do ngắn cho người đọc). ``disabled`` khi thiếu key."""

    created: dict[str, str] = field(default_factory=dict)
    errors: list[tuple[str, str]] = field(default_factory=list)
    disabled: bool = False


def api_key() -> str:
    return os.getenv("LCTA_API_KEY", "").strip()


def enabled() -> bool:
    return bool(api_key())


def base_url() -> str:
    return (os.getenv("LCTA_API_URL", "").strip() or DEFAULT_API_URL).rstrip("/")


def _chunks(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _extract_items(payload: Any) -> list[Any] | None:
    """Mảng kết quả từ JSON trả về: mảng ở gốc, hoặc nằm trong 1 khoá quen thuộc.
    Một object không bọc mảng (API trả 1 link dạng phẳng) được coi là mảng 1 phần tử."""
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return None
    for key in _LIST_KEYS:
        value = payload.get(key)
        if isinstance(value, list):
            return value
    if "affiliate_url" in payload or "error" in payload:
        return [payload]
    return None


def _item_source(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    for key in _SOURCE_KEYS:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _item_error(item: Any) -> str:
    if not isinstance(item, dict):
        return "phản hồi không đúng dạng"
    error = item.get("error")
    if error:
        return str(error)[:160]
    if item.get("ok") is False:
        return "lcta báo lỗi (không rõ lý do)"
    affiliate = item.get("affiliate_url")
    if not isinstance(affiliate, str) or not affiliate.strip():
        return "lcta không trả affiliate_url"
    return ""


def parse_batch(payload: Any, source_urls: list[str], result: LinkResult) -> None:
    """Ghép từng phần tử trả về với link gốc đã gửi: ưu tiên trường echo link gốc
    (``url``/``source_url``), không có thì theo thứ tự gửi lên. Link nào không ghép
    được hoặc API báo lỗi thì ghi vào ``errors``, không đoán bừa."""
    items = _extract_items(payload)
    if items is None:
        for url in source_urls:
            result.errors.append((url, "không đọc được phản hồi của lcta"))
        return

    remaining = list(source_urls)
    matched: dict[str, Any] = {}
    by_order: list[Any] = []
    for item in items:
        source = _item_source(item)
        if source in remaining and source not in matched:
            matched[source] = item
            remaining.remove(source)
        else:
            by_order.append(item)
    # Phần tử không echo link gốc: ghép theo thứ tự với các link còn lại.
    for url, item in zip(remaining, by_order, strict=False):
        matched[url] = item

    for url in source_urls:
        item = matched.get(url)
        if item is None:
            result.errors.append((url, "lcta không trả kết quả cho link này"))
            continue
        error = _item_error(item)
        if error:
            result.errors.append((url, error))
        else:
            result.created[url] = item["affiliate_url"].strip()


async def _post_batch(client: http_client.ScopedClient, urls: list[str], channel: str) -> Any:
    response = await client.post(
        f"{base_url()}{CREATE_PATH}",
        json={"urls": urls, "channel": channel},
    )
    if response.status_code == 401:
        raise PermissionError("LCTA_API_KEY bị từ chối (HTTP 401)")
    if response.status_code >= 400:
        raise RuntimeError(f"lcta trả HTTP {response.status_code}")
    return response.json()


async def create_affiliate_links(source_urls: list[str], channel: str = "facebook") -> LinkResult:
    """Tạo link affiliate cho các link Shopee gốc (bỏ trùng, giữ thứ tự).

    Gọi ``POST /api/bot/create`` theo lô tối đa ``BATCH_SIZE``; toàn bộ lượt bị
    chặn bởi ``TOTAL_TIMEOUT_SEC``. Không ném lỗi: xem ``LinkResult``.
    """
    result = LinkResult()
    urls = list(dict.fromkeys(u.strip() for u in source_urls if u and u.strip()))
    if not urls:
        return result
    key = api_key()
    if not key:
        result.disabled = True
        result.errors = [(url, DISABLED_REASON) for url in urls]
        return result

    pending = list(urls)
    try:
        async with asyncio.timeout(TOTAL_TIMEOUT_SEC):
            async with http_client.scoped(
                timeout=_REQUEST_TIMEOUT, headers={"x-api-key": key}
            ) as client:
                for batch in _chunks(urls, BATCH_SIZE):
                    payload = await _post_batch(client, batch, channel)
                    parse_batch(payload, batch, result)
                    for url in batch:
                        pending.remove(url)
    except TimeoutError:
        reason = f"lcta không phản hồi trong {int(TOTAL_TIMEOUT_SEC)} giây"
        logger.warning("Tạo link affiliate qua lcta quá hạn (%s link chưa xong).", len(pending))
    except PermissionError as exc:
        reason = str(exc)
        logger.warning("lcta từ chối API key (HTTP 401); kiểm tra LCTA_API_KEY.")
    except RuntimeError as exc:  # HTTP 4xx/5xx khác 401
        reason = str(exc)
        logger.warning("Tạo link affiliate qua lcta lỗi: %s", exc)
    except (httpx.HTTPError, ValueError) as exc:
        # ValueError: JSON hỏng. Không log body/header để không lộ key hay dữ liệu lạ.
        reason = f"không gọi được lcta ({type(exc).__name__})"
        logger.warning("Tạo link affiliate qua lcta lỗi: %s", type(exc).__name__)
    else:
        return result
    result.errors.extend((url, reason) for url in pending)
    return result
