"""Đọc nội dung 1 URL bất kỳ (bài báo, blog, trang web...) hoặc 1 feed
RSS/Atom, dùng làm tool cho /agent (xem ai/agent_service.py). Khác
ai/tavily_client.py (TÌM web theo từ khoá) - module này ĐỌC 1 URL/feed CỤ THỂ
người dùng đưa.

Đọc link qua Jina Reader (https://r.jina.ai/URL) - dịch vụ miễn phí, không
cần API key, trả về text/markdown đã làm sạch (bỏ nav/quảng cáo) từ HTML gốc,
không cần chạy trình duyệt headless. Đọc RSS qua thư viện feedparser.

`normalize_public_http_url()` chặn SSRF: vì URL này do NGƯỜI DÙNG gõ vào chat
rồi server tự fetch hộ, phải đảm bảo không thể trỏ vào localhost/mạng nội bộ/
endpoint metadata của Render/cloud khác - adapt từ agent_reach/utils/url.py
(dự án Agent-Reach, MIT License) vì đã xử lý khá đầy đủ các ca (IP literal,
hostname nội bộ, userinfo giả mạo, ký tự điều khiển...). Detector challenge
page của Jina/Cloudflare bên dưới cũng adapt cùng repo để tránh coi CAPTCHA
là nội dung thật.
"""

import asyncio
import calendar
import ipaddress
import logging
import socket
import time
from typing import Optional
from urllib.parse import urljoin, urlsplit

import httpx

from core import config
from services import x_reader

logger = logging.getLogger(__name__)

_JINA_READER_BASE_URL = "https://r.jina.ai/"

_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal"}
_ANTIBOT_SCAN_BYTES = 4096
# URL tuỳ ý người dùng đưa (mỗi host 1 pool kết nối): trần nhỏ để vài link chậm/treo
# không giữ hàng chục socket + bộ đệm TLS trên RAM 512 MB.
_LIMITS = httpx.Limits(max_connections=4, max_keepalive_connections=2)

_client: Optional[httpx.AsyncClient] = None


class WebReaderError(RuntimeError):
    """Lỗi khi đọc URL/RSS (URL không hợp lệ/bị chặn, HTTP lỗi, feed rỗng)."""


class FeedStaleError(WebReaderError):
    """Feed đọc được nhưng không có tin trong ``max_age_hours`` giờ (feed im vì cuối
    tuần/Tết, hoặc bị bỏ). ``newest_age_hours``: tin mới nhất cách đây bao nhiêu giờ."""

    def __init__(self, message: str, newest_age_hours: float):
        super().__init__(message)
        self.newest_age_hours = newest_age_hours


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        # follow_redirects=False: mỗi bước chuyển hướng tự kiểm tra lại SSRF (_get_public).
        _client = httpx.AsyncClient(
            timeout=config.WEB_READER_TIMEOUT_SEC, follow_redirects=False, limits=_LIMITS
        )
    return _client


async def close() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def normalize_public_http_url(raw_url: str) -> str:
    """Kiểm tra `raw_url` là 1 URL http(s) trỏ tới địa chỉ CÔNG KHAI, trả về
    URL đã chuẩn hoá nếu hợp lệ. Raise WebReaderError nếu:
      - không phải http/https, thiếu hostname, hoặc chứa ký tự điều khiển/
        khoảng trắng (dấu hiệu cố tình lách kiểm tra)
      - hostname là localhost/tên nội bộ đã biết
      - hostname resolve ra (hoặc chính là) 1 IP KHÔNG public (loopback,
        private, link-local - kể cả endpoint metadata cloud như
        169.254.169.254 - hoặc reserved)

    Đây là guard chống SSRF: URL này do người dùng gõ trong chat rồi server
    tự fetch hộ, nếu không chặn thì 1 user có thể ép bot tự gọi vào chính
    server của nó (localhost) hoặc endpoint metadata nội bộ của Render/cloud.
    """
    raw_url = (raw_url or "").strip()
    if not raw_url or any(ch.isspace() or ord(ch) < 0x20 for ch in raw_url):
        raise WebReaderError("URL không hợp lệ.")

    parts = urlsplit(raw_url)
    if parts.scheme not in ("http", "https"):
        raise WebReaderError("Chỉ hỗ trợ URL http:// hoặc https://.")
    if parts.username or parts.password:
        raise WebReaderError("URL không hợp lệ (không hỗ trợ userinfo trong URL).")

    hostname = parts.hostname
    if not hostname:
        raise WebReaderError("URL thiếu tên miền/host.")
    hostname_lower = hostname.lower()
    if hostname_lower in _BLOCKED_HOSTNAMES or hostname_lower.endswith(".local"):
        raise WebReaderError("Không được đọc link trỏ vào địa chỉ nội bộ.")

    # URL dạng IP literal (vd http://169.254.169.254/...) - kiểm tra thẳng.
    try:
        ip = ipaddress.ip_address(hostname)
        if not ip.is_global:
            raise WebReaderError("Không được đọc link trỏ vào địa chỉ IP nội bộ.")
        return raw_url
    except ValueError:
        pass  # hostname không phải IP literal, resolve DNS bên dưới.

    # Hostname dạng tên miền - resolve DNS rồi kiểm tra IP thật trỏ tới đâu,
    # phòng DNS rebinding (domain công khai nhưng trỏ vào IP nội bộ).
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise WebReaderError(f"Không phân giải được tên miền '{hostname}'.") from exc
    for info in infos:
        addr = info[4][0]
        try:
            if not ipaddress.ip_address(addr).is_global:
                raise WebReaderError("Link trỏ vào địa chỉ IP nội bộ, không được đọc.")
        except ValueError:
            continue
    return raw_url


async def normalize_public_http_url_async(raw_url: str) -> str:
    """Như normalize_public_http_url() nhưng phân giải DNS trong thread riêng -
    getaddrinfo đồng bộ có thể chặn cả event loop (mọi người dùng) vài giây."""
    return await asyncio.to_thread(normalize_public_http_url, raw_url)


_REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}
_MAX_REDIRECTS = 5
# Header mô tả body GỐC trên đường truyền - body trả về đã giải nén/cắt nên bỏ.
_DROP_HEADERS = {"content-encoding", "content-length", "transfer-encoding"}
# Loại nội dung được phép cho từng kiểu đọc (so khớp chuỗi con, không phân
# biệt hoa thường). Server không gửi Content-Type thì vẫn cho đọc.
HTML_TYPES = ("text/html", "application/xhtml+xml", "text/plain", "text/xml", "application/xml")
TEXT_TYPES = ("text/",)
FEED_TYPES = ("xml", "rss", "atom", "text/")


def _content_type(response: httpx.Response) -> str:
    return response.headers.get("content-type", "").split(";")[0].strip().lower()


async def _read_limited(response: httpx.Response, max_bytes: int, truncate: bool) -> bytes:
    """Đọc body dạng stream, dừng NGAY khi vượt max_bytes (tính sau giải nén,
    nên cả gzip bomb cũng không nạp quá trần vào RAM)."""
    declared = response.headers.get("content-length")
    if not truncate and declared and declared.isdigit() and int(declared) > max_bytes:
        raise WebReaderError(f"Nội dung quá lớn (> {max_bytes // 1024} KB), không đọc.")
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        if size + len(chunk) > max_bytes:
            if not truncate:
                raise WebReaderError(f"Nội dung quá lớn (> {max_bytes // 1024} KB), không đọc.")
            chunks.append(chunk[: max_bytes - size])
            logger.info("Cắt nội dung %s ở %s byte.", response.request.url, max_bytes)
            break
        chunks.append(chunk)
        size += len(chunk)
    return b"".join(chunks)


async def _get_public(
    url: str,
    *,
    max_bytes: Optional[int] = None,
    allowed_types: Optional[tuple[str, ...]] = None,
    truncate: bool = False,
    **kwargs,
) -> httpx.Response:
    """GET an URL while validating every redirect hop against the SSRF guard.

    Body được đọc dạng stream với trần ``max_bytes`` (mặc định
    WEB_READER_MAX_BYTES): vượt trần thì cắt (``truncate=True``, dùng cho
    HTML/text) hoặc raise WebReaderError. Phản hồi 200 có Content-Type ngoài
    ``allowed_types`` (vd PDF, video khi cần HTML) bị từ chối TRƯỚC khi tải body.
    Trả httpx.Response đã đọc sẵn body (giữ interface .text/.content/.headers)."""
    limit = max_bytes or config.WEB_READER_MAX_BYTES
    current = await normalize_public_http_url_async(url)
    for _ in range(_MAX_REDIRECTS + 1):
        location = None
        async with _get_client().stream("GET", current, **kwargs) as response:
            if response.status_code in _REDIRECT_STATUS_CODES:
                location = response.headers.get("location")
            if not location:
                ctype = _content_type(response)
                if (
                    response.status_code == 200
                    and allowed_types
                    and ctype
                    and not any(kind in ctype for kind in allowed_types)
                ):
                    raise WebReaderError(f"Loại nội dung không hỗ trợ ({ctype}).")
                body = await _read_limited(response, limit, truncate)
                headers = [
                    (key, value)
                    for key, value in response.headers.multi_items()
                    if key.lower() not in _DROP_HEADERS
                ]
                return httpx.Response(
                    response.status_code, headers=headers, content=body, request=response.request
                )
        current = await normalize_public_http_url_async(urljoin(current, location))
    raise WebReaderError(f"Link chuyển hướng quá {_MAX_REDIRECTS} lần.")


_FALLBACK_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_STRIP_TAGS = ("script", "style", "nav", "header", "footer", "aside", "noscript", "form", "svg")


def _extract_readable_text(html: str) -> str:
    """Bóc text đọc được từ HTML thô, bỏ script/style/nav/menu... - dùng khi
    Jina Reader lỗi (xem _fetch_direct)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all(_STRIP_TAGS):
        tag.decompose()
    lines = (line.strip() for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


def _is_antibot_page(body: bytes) -> bool:
    """Nhận diện challenge page có tín hiệu mạnh, tránh coi CAPTCHA là nội dung."""
    sample = body[:_ANTIBOT_SCAN_BYTES].decode("utf-8", errors="ignore").casefold()
    jina_captcha_warning = "warning:" in sample and "requiring captcha" in sample
    challenge_structure = any(
        marker in sample
        for marker in (
            "title: just a moment...",
            "## performing security verification",
            "title: attention required! | cloudflare",
        )
    )
    cloudflare_block = "title: attention required! | cloudflare" in sample and (
        "ray id" in sample or "/cdn-cgi/challenge-platform/" in sample
    )
    return (jina_captcha_warning and challenge_structure) or cloudflare_block


async def _fetch_direct(url: str) -> str:
    """Fallback khi Jina Reader lỗi/rỗng: 1 số trang (đặc biệt tin tức VN)
    chặn/rate-limit riêng IP hoặc User-Agent của các dịch vụ reader/proxy
    như Jina bằng WAF, dù vẫn cho trình duyệt (hoặc fetcher có User-Agent
    giống trình duyệt) truy cập nội dung công khai bình thường - tự fetch
    HTML thô với User-Agent giả trình duyệt rồi bóc text bằng BeautifulSoup
    (đã có sẵn qua dependency của vnstock, không thêm gánh nặng RAM đáng kể
    trên Render free)."""
    response = await _get_public(
        url,
        headers={"User-Agent": _FALLBACK_USER_AGENT},
        allowed_types=HTML_TYPES,
        truncate=True,
    )
    if response.status_code != 200:
        raise WebReaderError(f"Không đọc được link (HTTP {response.status_code}).")

    text = _extract_readable_text(response.text)
    if not text:
        raise WebReaderError("Trang này không có nội dung đọc được (có thể chặn bot).")
    return text


async def read_url(raw_url: str) -> str:
    """Đọc 1 URL, trả về text đã làm sạch (cắt ở WEB_READER_MAX_CHARS ký tự).
    Thử Jina Reader trước; nếu lỗi/rỗng (1 số trang tin VN chặn riêng IP/UA
    của các dịch vụ reader/proxy như Jina dù vẫn cho trình duyệt thường
    truy cập bình thường) thì rơi xuống _fetch_direct() - tự fetch HTML rồi
    bóc text bằng BeautifulSoup. Raise WebReaderError nếu URL không hợp lệ/
    bị chặn, hoặc CẢ 2 cách đều lỗi.

    Link bài X (Twitter) đọc qua services.x_reader (cả thread, bài dài); Jina gặp X thường
    chỉ thấy tường đăng nhập. x_reader lỗi mạng/định dạng thì vẫn thử Jina như cũ; bài
    đã xoá/tài khoản khoá thì báo luôn."""
    if x_reader.is_x_url(raw_url):
        try:
            return await x_reader.read_text(raw_url, max_chars=config.WEB_READER_MAX_CHARS)
        except x_reader.XPostUnavailable as exc:
            raise WebReaderError(f"Không đọc được bài X ({exc}).") from exc
        except x_reader.XReaderError as exc:
            logger.warning("Đọc X '%s' lỗi (%s), thử Jina.", raw_url, exc)
    url = await normalize_public_http_url_async(raw_url)

    text = ""
    status_code: Optional[int] = None
    try:
        response = await _get_public(
            f"{_JINA_READER_BASE_URL}{url}", allowed_types=TEXT_TYPES, truncate=True
        )
        status_code = response.status_code
        if status_code == 200:
            if _is_antibot_page(response.content):
                logger.info("Jina Reader trả challenge page cho '%s', thử fetch trực tiếp.", url)
            else:
                text = response.text.strip()
    except (httpx.HTTPError, WebReaderError) as exc:
        logger.warning("Jina Reader lỗi cho '%s' (%s), thử fetch trực tiếp.", url, exc)

    if not text:
        if status_code is not None and status_code != 200:
            logger.warning(
                "Jina Reader trả HTTP %d cho '%s', thử fetch trực tiếp.", status_code, url
            )
        logger.info("Jina Reader không đọc được '%s', thử fetch trực tiếp.", url)
        try:
            text = await _fetch_direct(url)
        except httpx.HTTPError as exc:
            # Giữ đúng hợp đồng "chỉ raise WebReaderError": nơi gọi (đọc bài báo,
            # web_search đọc sâu, agent) chỉ bắt WebReaderError.
            raise WebReaderError(f"Không kết nối được trang ({type(exc).__name__}).") from exc

    if len(text) > config.WEB_READER_MAX_CHARS:
        text = text[: config.WEB_READER_MAX_CHARS] + "\n\n[... đã cắt bớt, nội dung dài hơn]"
    return text


def _entry_timestamp(entry) -> float | None:
    """Giờ đăng (epoch UTC) của 1 mục feed; None nếu feed không ghi hoặc ghi sai."""
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    try:
        return float(calendar.timegm(parsed))
    except (OverflowError, TypeError, ValueError):
        return None


async def read_rss(raw_url: str, limit: int = 0, *, max_age_hours: float = 0) -> str:
    """Đọc feed RSS/Atom, trả về text liệt kê tối đa `limit` (mặc định
    RSS_READER_MAX_ITEMS) mục mới nhất: tiêu đề, ngày đăng, tóm tắt ngắn,
    link. Raise WebReaderError nếu URL không hợp lệ/bị chặn hoặc feed lỗi.

    ``max_age_hours`` > 0: bỏ mục đăng cũ hơn ngần ấy giờ TRƯỚC khi lấy `limit`
    mục (bản tin sáng không lẫn tin cũ của feed ít cập nhật); mục không ghi ngày
    vẫn giữ. Không còn mục nào thì raise WebReaderError."""
    import feedparser

    url = await normalize_public_http_url_async(raw_url)
    limit = limit if limit and limit > 0 else config.RSS_READER_MAX_ITEMS

    # User-Agent trình duyệt: VnExpress trả 404 cho UA mặc định "python-httpx"
    # (log 21/10/2026: kinh-doanh.rss, tin-moi-nhat.rss đều 404).
    response = await _get_public(
        url, headers={"User-Agent": _FALLBACK_USER_AGENT}, allowed_types=FEED_TYPES
    )
    if response.status_code != 200:
        raise WebReaderError(f"Không đọc được feed (HTTP {response.status_code}).")

    parsed = feedparser.parse(response.content)
    if parsed.bozo and not parsed.entries:
        raise WebReaderError("URL này không phải feed RSS/Atom hợp lệ.")
    if not parsed.entries:
        raise WebReaderError("Feed không có mục nào.")

    entries = parsed.entries
    if max_age_hours > 0:
        now = time.time()
        cutoff = now - max_age_hours * 3600
        fresh = [e for e in entries if (ts := _entry_timestamp(e)) is None or ts >= cutoff]
        if not fresh:
            # Mọi mục đều có ngày (mục không ngày luôn được giữ) và đều cũ.
            newest = max(_entry_timestamp(e) or 0.0 for e in entries)
            age = (now - newest) / 3600
            raise FeedStaleError(
                f"Feed không có tin nào trong {max_age_hours:g} giờ qua "
                f"(tin mới nhất cách đây {age / 24:.0f} ngày).",
                age,
            )
        entries = fresh

    feed_title = parsed.feed.get("title") or url
    lines = [f"[Feed: {feed_title}]"]
    for i, entry in enumerate(entries[:limit], start=1):
        title = entry.get("title") or "(không có tiêu đề)"
        published = entry.get("published") or entry.get("updated") or ""
        summary = (entry.get("summary") or "").strip()
        if len(summary) > 300:
            summary = summary[:300] + "..."
        link = entry.get("link") or ""
        header = f"{i}. {title}" + (f" ({published})" if published else "")
        lines.append(f"{header}\n{summary}\n{link}".strip())

    return "\n\n".join(lines)
