"""Đọc bài / thread X (Twitter) công khai: không cần tài khoản, API key hay trình duyệt.

Port rút gọn (async, httpx) từ ``x_thread.py`` của dự án muse-tan
(https://github.com/nyanshiba/muse-tan, MIT License, Copyright (c) 2026 nyanshiba); bản đó
port từ plugin OpenCode ``x-thread`` (harness-bonsai, MIT):

- Nội dung bài: ``cdn.syndication.twimg.com/tweet-result`` - JSON công khai nhưng KHÔNG
  chính thức, X có thể đổi bất cứ lúc nào (lỗi thì web_reader.read_url quay về Jina).
- Trang ``x.com/<tác giả>/status/<id>`` (HTML không đăng nhập) chỉ dùng làm chỉ mục id bài
  tiếp theo của thread và để lấy đủ chữ bài dài (note tweet) / X Article. HTML thô không
  ra khỏi module.

Ghép thread: đi ngược ``in_reply_to_status_id_str`` qua các bài của CÙNG tác giả (bài người
khác ngay phía trên giữ làm ngữ cảnh "đang trả lời"), rồi đi xuôi chuỗi tác giả tự trả lời
mình: id ứng viên lấy từ trang bài mới nhất (theo thứ tự X hiển thị), kiểm từng id qua
syndication. Bài trích dẫn lấy kèm 1 tầng từ chính payload. Bình luận người khác không lấy.

Dùng lịch sự, có trần (RAM 512 MB): mỗi lần đọc tối đa ``MAX_SYND_FETCHES`` lệnh
syndication, ``MAX_PAGES`` trang (mỗi trang tối đa ``PAGE_MAX_BYTES``), ``MAX_POSTS`` bài,
hạn chót ``budget_sec``; không quét hàng loạt, không theo dõi định kỳ, không lấy dòng thời
gian tài khoản (endpoint đó trả 429 ngay). Kết nối keep-alive dùng chung services.http_client:
URL do code tự dựng từ id số + tên tài khoản đã kiểm, chỉ tới 2 host cố định nên không qua
lớp chống SSRF của web_reader.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import html as htmlmod
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx

from services import http_client

logger = logging.getLogger(__name__)
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

SYND_URL = "https://cdn.syndication.twimg.com/tweet-result"
PAGE_BASE = "https://x.com"
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
SYND_TIMEOUT_SEC = 10.0
PAGE_TIMEOUT_SEC = 15.0
SYND_MAX_BYTES = 256 * 1024
PAGE_MAX_BYTES = 1024 * 1024
PHOTO_MAX_BYTES = 3 * 1024 * 1024
PHOTO_TIMEOUT_SEC = 20.0
_PHOTO_HOST = "pbs.twimg.com"
MAX_UP = 12  # số bài đi ngược tối đa (cùng tác giả)
MAX_POSTS = 25
MAX_HOPS = 8
MAX_PROBE_PER_HOP = 6
MAX_SYND_FETCHES = 40
MAX_PAGES = 6
DEFAULT_BUDGET_SEC = 25.0
MAX_CHARS = 12000
_QUOTE_CHARS = 500
_CONTEXT_CHARS = 400

_HANDLE_RE = re.compile(r"[A-Za-z0-9_]{1,15}")
_STATUS_PATH_RE = re.compile(r"^/(?:i/web|([A-Za-z0-9_]{1,15}))/status(?:es)?/(\d{1,25})(?:/|$)")
_X_HOSTS = frozenset(
    {
        "x.com",
        "www.x.com",
        "mobile.x.com",
        "m.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
        "m.twitter.com",
        # Bản sao hay được chia sẻ thay link gốc (hiện ảnh xem trước tốt hơn).
        "fxtwitter.com",
        "www.fxtwitter.com",
        "vxtwitter.com",
        "www.vxtwitter.com",
        "fixupx.com",
        "fixvx.com",
    }
)
_REST_ID_RE = re.compile(r'\\?"rest_id\\?":\\?"(\d{19})\\?"')
_CONVERSATION_RE = re.compile(r"conversationthread-(\d{19})")
_FALLBACK_ID_RE = re.compile(r"\b[12]\d{18}\b")
_TEXT_RE = re.compile(r'"text":"((?:[^"\\]|\\.)*)"')
_EXPANDED_RE = re.compile(
    r'"expanded_url":"((?:[^"\\]|\\.)*)"[^{}]{0,240}?"url":"((?:[^"\\]|\\.)*)"'
)
_LEADING_MENTIONS_RE = re.compile(r"^(?:@\w{1,15}\s+)+")
_WS_RE = re.compile(r"\s+")


class XReaderError(RuntimeError):
    """Không đọc được (mạng, X chặn hoặc đổi định dạng) - nơi gọi có thể thử cách khác."""


class XPostUnavailable(XReaderError):
    """Bài không tồn tại, đã xoá, hoặc tài khoản khoá/riêng tư - cách khác cũng không đọc được."""


@dataclass(frozen=True)
class Target:
    post_id: str
    author: str | None = None


def _parse_status_url(url: str) -> Target | None:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    if (parts.hostname or "").lower() not in _X_HOSTS:
        return None
    match = _STATUS_PATH_RE.match(parts.path)
    if not match:
        return None
    author = match.group(1)
    if author and author.lower() == "i":
        author = None
    return Target(match.group(2), author)


def parse_target(url: str, *, allow_id: bool = False) -> Target | None:
    """Link bài X (x.com, twitter.com, fxtwitter/vxtwitter, publish.twitter.com/?url=...)
    -> Target; ``allow_id``: nhận cả id số trần."""
    url = (url or "").strip()
    if allow_id and re.fullmatch(r"\d{5,25}", url):
        return Target(url)
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if (parts.hostname or "").lower() == "publish.twitter.com":
        inner = parse_qs(parts.query).get("url", [""])[0]
        return _parse_status_url(inner) if inner else None
    return _parse_status_url(url)


def is_x_url(url: str) -> bool:
    return parse_target(url) is not None


# ─── Dữ liệu ─────────────────────────────────────────────────────────────────


@dataclass
class Post:
    id: str
    author: str
    name: str = ""
    text: str = ""  # đã bỏ @tên đầu câu (bài trả lời), link ảnh t.co, đã mở link t.co
    raw_text: str = ""  # chữ gốc syndication - để khớp bài dài trong trang
    created_at: dt.datetime | None = None
    lang: str = ""
    parent: str | None = None
    likes: int | None = None
    photos: list[str] = field(default_factory=list)
    links: dict[str, str] = field(default_factory=dict)  # t.co -> link thật
    media_tco: frozenset[str] = frozenset()
    is_note: bool = False
    article_title: str = ""
    article_preview: str = ""
    full_text: str = ""
    quote: Post | None = None

    @property
    def body(self) -> str:
        if self.full_text:
            return self.full_text
        if self.article_title:
            return "\n\n".join(x for x in (f"# {self.article_title}", self.article_preview) if x)
        return self.text


@dataclass
class Thread:
    start_id: str
    posts: list[Post]  # chuỗi bài của tác giả, cũ -> mới
    context: list[Post] = field(default_factory=list)  # bài người khác ngay phía trên
    partial: bool = False  # dừng sớm vì hạn chót/trần - có thể còn bài tiếp
    page_ok: bool = True  # đọc được trang bài để dò bài tiếp theo
    longform_missing: int = 0  # bài dài chỉ lấy được phần đầu

    @property
    def author(self) -> str:
        return self.posts[0].author

    @property
    def lang(self) -> str:
        return self.posts[0].lang

    @property
    def url(self) -> str:
        return f"https://x.com/{self.author}/status/{self.start_id}"

    @property
    def photos(self) -> list[str]:
        return [url for post in self.posts for url in post.photos]


def _id_key(post_id: str) -> tuple[int, str]:
    return len(post_id), post_id


def _int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _parse_time(raw) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def _expand(text: str, links: dict[str, str], media_tco: frozenset[str]) -> str:
    for tco in sorted(media_tco, key=len, reverse=True):
        text = text.replace(tco, "")
    for tco in sorted(links, key=len, reverse=True):
        text = text.replace(tco, links[tco])
    return text


def clean_text(raw: str, links: dict[str, str], media_tco: frozenset[str], *, reply: bool) -> str:
    text = htmlmod.unescape(raw or "")
    if reply:
        text = _LEADING_MENTIONS_RE.sub("", text) or text
    return _expand(text, links, media_tco).strip()


def to_post(payload: dict, *, with_quote: bool = True) -> Post:
    user = payload.get("user") if isinstance(payload.get("user"), dict) else {}
    entities = payload.get("entities") if isinstance(payload.get("entities"), dict) else {}
    links = {
        str(e["url"]): str(e["expanded_url"])
        for e in entities.get("urls") or []
        if isinstance(e, dict) and e.get("url") and e.get("expanded_url")
    }
    media = [m for m in payload.get("mediaDetails") or [] if isinstance(m, dict)]
    media_tco = frozenset(
        str(e["url"])
        for e in [*(entities.get("media") or []), *media]
        if isinstance(e, dict) and e.get("url")
    )
    photos = [
        str(m["media_url_https"])
        for m in media
        if m.get("type") == "photo" and str(m.get("media_url_https") or "").startswith("https://")
    ]
    parent = payload.get("in_reply_to_status_id_str") or None
    raw = str(payload.get("text") or "")
    article = payload.get("article") if isinstance(payload.get("article"), dict) else {}
    quote = None
    quoted = payload.get("quoted_tweet")
    if with_quote and isinstance(quoted, dict) and str(quoted.get("id_str") or "").isdigit():
        quote = to_post(quoted, with_quote=False)
    return Post(
        id=str(payload["id_str"]),
        author=str(user.get("screen_name") or "?"),
        name=str(user.get("name") or ""),
        text=clean_text(raw, links, media_tco, reply=bool(parent)),
        raw_text=raw,
        created_at=_parse_time(payload.get("created_at")),
        lang=str(payload.get("lang") or ""),
        parent=str(parent) if parent else None,
        likes=_int(payload.get("favorite_count")),
        photos=photos,
        links=links,
        media_tco=media_tco,
        is_note="note_tweet" in payload,
        article_title=str(article.get("title") or ""),
        article_preview=str(article.get("preview_text") or ""),
        quote=quote,
    )


# ─── Bóc trang x.com (thuần code, test offline) ──────────────────────────────


def _unescape_page(page: str) -> str:
    # JSON nằm trong chuỗi JS của trang: \" -> ", \\ -> \.
    return page.replace('\\"', '"').replace("\\\\", "\\")


def _json_str(raw: str) -> str | None:
    try:
        # Chuỗi JS còn \' (JSON không có) -> '.
        value = json.loads(f'"{raw.replace(chr(92) + chr(39), chr(39))}"')
    except ValueError:
        return None
    return value if isinstance(value, str) else None


def candidates_in(page: str, known: set[str], newer_than: str) -> list[str]:
    """Id bài mới hơn ``newer_than`` có trong trang, theo thứ tự X hiển thị (bài tác giả
    tự trả lời thường đứng đầu), bỏ id đã xét."""
    found = list(dict.fromkeys(_REST_ID_RE.findall(page) + _CONVERSATION_RE.findall(page)))
    if not found:
        found = list(dict.fromkeys(_FALLBACK_ID_RE.findall(page)))
    floor = _id_key(newer_than)
    return [c for c in found if _id_key(c) > floor and c not in known]


def _norm(text: str) -> str:
    return _WS_RE.sub(" ", text or "").strip()


_TCO_RE = re.compile(r"https?://t\.co/\w+", re.I)


def _plain_note(text: str) -> str:
    # X gói lại link t.co khác nhau giữa syndication và trang, chữ trong trang có thể không
    # kèm @tên tự động của bài trả lời: so khớp bỏ hết t.co và @tên đầu câu.
    plain = _norm(_TCO_RE.sub(" ", text))
    return re.sub(r"…$", "", _LEADING_MENTIONS_RE.sub("", plain)).strip()


def _note_key(text: str) -> str:
    return _plain_note(text)[:120]


def note_full_text(page: str, truncated: str) -> str | None:
    """Chữ đầy đủ của bài dài (note tweet) trong trang: chuỗi "text" dài nhất bắt đầu
    đúng bằng phần đầu syndication trả về và dài hơn nó (bỏ link t.co khi so)."""
    key = _note_key(truncated)
    if not page or not key:
        return None
    best, best_len = None, len(_plain_note(truncated))
    for match in _TEXT_RE.finditer(_unescape_page(page)):
        value = _json_str(match.group(1))
        if value is None:
            continue
        plain = _plain_note(value)
        if len(plain) > best_len and plain.startswith(key):
            best, best_len = value, len(plain)
    return best


def links_from_page(page: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for match in _EXPANDED_RE.finditer(_unescape_page(page)):
        url, tco = _json_str(match.group(1)), _json_str(match.group(2))
        if url and tco and tco.startswith("https://t.co/") and tco not in out:
            out[tco] = url
    return out


def _json_array_at(text: str, start: int):
    depth, in_str, esc = 0, False, False
    for index in range(start, len(text)):
        char = text[index]
        if in_str:
            if esc:
                esc = False
            elif char == "\\":
                esc = True
            elif char == '"':
                in_str = False
            continue
        if char == '"':
            in_str = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start : index + 1])
                except ValueError:
                    return None
    return None


def _article_code_blocks(page: str) -> list[str]:
    codes: list[str] = []
    for match in re.finditer(r'class="x-article-code group', page):
        pre_start = page.find("<pre", match.start())
        pre_end = page.find("</pre>", pre_start) if pre_start >= 0 else -1
        if pre_end < 0:
            continue
        text = htmlmod.unescape(re.sub(r"<[^>]+>", "", page[pre_start:pre_end])).strip()
        if text and text not in codes:
            codes.append(text)
    return codes


def article_full_text(page: str, title: str, preview: str) -> str | None:
    """Thân X Article dựng lại từ các khối ``content_state`` (kiểu Draft.js) trong trang."""
    unescaped = _unescape_page(page or "")
    index = unescaped.find('"content_state"')
    blocks_at = unescaped.find('"blocks":', index) if index >= 0 else -1
    start = unescaped.find("[", blocks_at) if blocks_at >= 0 else -1
    blocks = _json_array_at(unescaped, start) if start >= 0 else None
    if not isinstance(blocks, list):
        return None
    parts: list[tuple[str, str]] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        kind = str(block.get("type") or "unstyled")
        text = str(block.get("text") or "")
        if kind == "atomic":
            parts.append(("atomic", ""))
        elif text.strip():
            parts.append(("text", f"## {text}" if kind.startswith("header") else text))
    texts = [value for kind, value in parts if kind == "text"]
    if not texts:
        return None
    plain = re.sub(r"^## ", "", "\n\n".join(texts), flags=re.M)
    if preview and not _norm(plain).startswith(_norm(preview)[:40]):
        return None
    codes = _article_code_blocks(unescaped)
    atomic_at = [i for i, (kind, _) in enumerate(parts) if kind == "atomic"]
    if len(codes) == 1 and atomic_at:
        parts[atomic_at[-1]] = ("text", f"```\n{codes[0]}\n```")
    else:
        parts.extend(("text", f"```\n{code}\n```") for code in codes)
    body = "\n\n".join(value for kind, value in parts if kind == "text")
    if title and _norm(title) not in _norm(body):
        body = f"# {title}\n\n{body}"
    return body


# ─── Tải ─────────────────────────────────────────────────────────────────────


async def _fetch(
    url: str,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    timeout_sec: float,
    max_bytes: int,
) -> tuple[int, str, bytes]:
    """(HTTP status, content-type, body cắt ở ``max_bytes``). Raise httpx.HTTPError."""
    client = http_client.get_client()
    request_timeout = httpx.Timeout(timeout_sec, connect=min(8.0, timeout_sec))
    async with client.stream(
        "GET", url, params=params, headers=headers, timeout=request_timeout
    ) as response:
        chunks: list[bytes] = []
        size = 0
        async for chunk in response.aiter_bytes():
            if size + len(chunk) > max_bytes:
                chunks.append(chunk[: max_bytes - size])
                break
            chunks.append(chunk)
            size += len(chunk)
        return response.status_code, response.headers.get("content-type", ""), b"".join(chunks)


class _Fetcher:
    """Đếm lệnh, giữ trang đã tải (tối đa MAX_PAGES) và hạn chót cho 1 lần đọc."""

    def __init__(self, budget_sec: float):
        self.deadline = time.monotonic() + budget_sec
        self.synd_calls = 0
        self.page_calls = 0
        self.pages: dict[str, str] = {}
        self.capped = False

    def time_left(self) -> float:
        return self.deadline - time.monotonic()

    def _timeout(self, limit: float) -> float:
        left = self.time_left()
        if left <= 0.5:
            raise httpx.TimeoutException("hết hạn chót đọc X")
        return min(limit, left)

    async def synd(self, post_id: str, *, required: bool = False) -> dict | None:
        """Payload bài; None khi không đọc được (``required``: raise thay vì None)."""
        if self.synd_calls >= MAX_SYND_FETCHES:
            self.capped = True
            if required:
                raise XReaderError("đọc quá nhiều bài trong 1 lần")
            return None
        self.synd_calls += 1
        try:
            status, _ctype, body = await _fetch(
                SYND_URL,
                params={"id": post_id, "lang": "en", "token": "0"},
                headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
                timeout_sec=self._timeout(SYND_TIMEOUT_SEC),
                max_bytes=SYND_MAX_BYTES,
            )
        except httpx.HTTPError as exc:
            if isinstance(exc, httpx.TimeoutException):
                self.capped = True
            if required:
                raise XReaderError(f"không kết nối được X ({type(exc).__name__})") from exc
            return None
        error: XReaderError | None = None
        data = None
        if status == 404 or (status == 200 and len(body.strip()) <= 2):
            error = XPostUnavailable("bài không tồn tại, đã xoá hoặc tài khoản khoá")
        elif status != 200:
            error = XReaderError(f"X trả HTTP {status}")
        else:
            try:
                data = json.loads(body.decode("utf-8", "replace"))
            except ValueError:
                error = XReaderError("X trả dữ liệu lạ")
        if error is None and not (
            isinstance(data, dict) and str(data.get("id_str") or "").isdigit()
        ):
            tombstone = isinstance(data, dict) and "tombstone" in str(data.get("__typename", ""))
            error = (
                XPostUnavailable("bài đã bị ẩn hoặc xoá")
                if tombstone or isinstance(data, dict) and data.get("tombstone")
                else XReaderError("X trả dữ liệu lạ")
            )
        if error is not None:
            if required:
                raise error
            return None
        return data

    async def page(self, post_id: str, author: str) -> str:
        """HTML trang bài (đã tải thì lấy lại), "" khi không tải được."""
        if post_id in self.pages:
            return self.pages[post_id]
        if not _HANDLE_RE.fullmatch(author or ""):
            author = "i"
        for attempt in range(2):
            if self.page_calls >= MAX_PAGES or self.time_left() < 2:
                self.capped = True
                return ""
            self.page_calls += 1
            try:
                status, ctype, body = await _fetch(
                    f"{PAGE_BASE}/{author}/status/{post_id}",
                    headers={
                        "User-Agent": _USER_AGENT,
                        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                        "Accept-Language": "en",
                    },
                    timeout_sec=self._timeout(PAGE_TIMEOUT_SEC),
                    max_bytes=PAGE_MAX_BYTES,
                )
            except httpx.HTTPError:
                status, ctype, body = 0, "", b""
            if status == 200 and body and (not ctype or "html" in ctype.lower()):
                page = body.decode("utf-8", "replace")
                self.pages[post_id] = page
                return page
            if attempt == 0:
                await asyncio.sleep(1.0)
        return ""


# ─── Ghép thread ─────────────────────────────────────────────────────────────


def _same(a: str, b: str) -> bool:
    return a.lower() == b.lower()


async def _complete_longform(fetcher: _Fetcher, post: Post) -> bool:
    """Lấy đủ chữ bài dài: thử trong các trang đã tải trước (trang bài sau chứa cả các bài
    phía trên của thread), không có mới tải trang của chính bài."""

    def from_page(page: str) -> str | None:
        if post.is_note:
            return note_full_text(page, post.raw_text)
        return article_full_text(page, post.article_title, post.article_preview)

    full = None
    for page in list(fetcher.pages.values()):
        full = from_page(page)
        if full:
            break
    if not full:
        page = await fetcher.page(post.id, post.author)
        full = from_page(page) if page else None
    if not full:
        return False
    links = dict(post.links)
    for page in fetcher.pages.values():
        for tco, url in links_from_page(page).items():
            links.setdefault(tco, url)
    post.full_text = clean_text(full, links, post.media_tco, reply=bool(post.parent))
    return True


async def fetch_thread(url: str, *, budget_sec: float = DEFAULT_BUDGET_SEC) -> Thread:
    """Đọc bài + thread của tác giả. Raise XPostUnavailable / XReaderError."""
    target = parse_target(url, allow_id=True)
    if target is None:
        raise XReaderError("link X không hợp lệ")
    fetcher = _Fetcher(budget_sec)
    start = to_post(await fetcher.synd(target.post_id, required=True))
    author = start.author
    chain = [start]
    context: list[Post] = []
    known = {start.id}
    cursor = start.parent
    while cursor and cursor not in known:
        if len(chain) >= MAX_UP:
            fetcher.capped = True
            break
        known.add(cursor)
        payload = await fetcher.synd(cursor)
        if payload is None:
            break
        post = to_post(payload)
        if not _same(post.author, author):
            context.append(post)
            break
        chain.append(post)
        cursor = post.parent
    posts = sorted(chain, key=lambda p: _id_key(p.id))

    page_ok = True
    for _hop in range(MAX_HOPS):
        if len(posts) >= MAX_POSTS:
            fetcher.capped = True
            break
        newest = posts[-1]
        page = await fetcher.page(newest.id, author)
        if not page:
            page_ok = False
            break
        ids = {p.id for p in posts}
        added = 0
        for candidate in candidates_in(page, known, newest.id)[:MAX_PROBE_PER_HOP]:
            known.add(candidate)
            payload = await fetcher.synd(candidate)
            if payload is None:
                continue
            post = to_post(payload)
            if _same(post.author, author) and post.parent in ids and len(posts) < MAX_POSTS:
                posts.append(post)
                ids.add(post.id)
                added += 1
        posts.sort(key=lambda p: _id_key(p.id))
        if not added:
            break
    else:
        fetcher.capped = True

    missing = 0
    for post in posts:
        if (post.is_note or post.article_title) and not await _complete_longform(fetcher, post):
            missing += 1
    for post in context:
        if post.is_note:
            await _complete_longform(fetcher, post)
    fetcher.pages.clear()
    return Thread(
        start_id=start.id,
        posts=posts,
        context=context,
        partial=fetcher.capped,
        page_ok=page_ok,
        longform_missing=missing,
    )


# ─── Định dạng ───────────────────────────────────────────────────────────────


def _short(text: str, limit: int) -> str:
    text = _norm(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _post_block(post: Post, index: int, total: int) -> str:
    lines = [post.body.strip() or "(bài không có chữ)"]
    if post.photos:
        lines.append(f"🖼️ {len(post.photos)} ảnh")
    if post.quote is not None:
        lines.append(f"💬 Trích dẫn @{post.quote.author}: {_short(post.quote.body, _QUOTE_CHARS)}")
    block = "\n".join(lines)
    return f"{index}/{total} {block}" if total > 1 else block


def thread_notes(thread: Thread) -> list[str]:
    notes = []
    if not thread.page_ok:
        notes.append("⚠️ X không trả trang bài nên chưa dò được các bài tiếp theo của thread.")
    elif thread.partial:
        notes.append(
            "⚠️ Thread có thể còn bài tiếp theo (dài quá hoặc X trả chậm), mở link để xem đủ."
        )
    if thread.longform_missing:
        notes.append(f"⚠️ {thread.longform_missing} bài dài chỉ lấy được phần đầu.")
    return notes


def format_thread(thread: Thread, max_chars: int = MAX_CHARS, *, link: bool = True) -> str:
    first = thread.posts[0]
    who = f"{first.name} (@{first.author})" if first.name else f"@{first.author}"
    total = len(thread.posts)
    meta = [f"{total} bài"] if total > 1 else []
    if first.created_at is not None:
        meta.append(first.created_at.astimezone(VN_TZ).strftime("%H:%M %d/%m/%Y"))
    if first.likes is not None:
        meta.append(f"❤️ {_number(first.likes)}")
    head = f"🐦 {'Thread' if total > 1 else 'Bài'} của {who} trên X"
    parts = [head + ("\n" + " · ".join(meta) if meta else "")]
    parts += [
        f"↩️ Đang trả lời @{c.author}: {_short(c.body, _CONTEXT_CHARS)}" for c in thread.context
    ]
    used = sum(len(p) + 2 for p in parts)
    cut = False
    for index, post in enumerate(thread.posts, 1):
        block = _post_block(post, index, total)
        if used + len(block) > max_chars:
            room = max_chars - used
            if index == 1 and room > 200:
                parts.append(block[:room].rstrip() + "…")
            cut = True
            break
        parts.append(block)
        used += len(block) + 2
    if cut:
        parts.append("[... thread dài, đã cắt bớt - đọc tiếp ở link bên dưới]")
    parts += thread_notes(thread)
    if link:
        parts.append(f"🔗 {thread.url}")
    return "\n\n".join(parts)


async def read_text(url: str, *, max_chars: int = MAX_CHARS) -> str:
    """Thread dạng chữ cho web_reader.read_url (chat AI, /agent doc_link, tra web đọc sâu)."""
    return format_thread(await fetch_thread(url), max_chars)


async def fetch_post(url: str, *, budget_sec: float = 10.0) -> Post:
    """Chỉ 1 bài (không ghép thread) + chữ đầy đủ nếu là bài dài - cho bản tin /tinai."""
    target = parse_target(url, allow_id=True)
    if target is None:
        raise XReaderError("link X không hợp lệ")
    fetcher = _Fetcher(budget_sec)
    post = to_post(await fetcher.synd(target.post_id, required=True))
    if post.is_note or post.article_title:
        await _complete_longform(fetcher, post)
    fetcher.pages.clear()
    return post


async def fetch_photo(url: str, *, variant: str = "medium") -> tuple[bytes, str]:
    """(byte ảnh, đuôi file) của ảnh đính kèm bài X: chỉ ``https://pbs.twimg.com/media/``,
    bản ``variant`` (small 680px, medium 1200px), tối đa PHOTO_MAX_BYTES."""
    parts = urlsplit(url or "")
    if (
        parts.scheme != "https"
        or parts.hostname != _PHOTO_HOST
        or not parts.path.startswith("/media/")
    ):
        raise XReaderError("link ảnh không phải ảnh bài X")
    ext = os.path.splitext(parts.path)[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".jpg"
    try:
        status, ctype, body = await _fetch(
            f"https://{_PHOTO_HOST}{parts.path}",
            params={"name": variant},
            headers={"User-Agent": _USER_AGENT, "Accept": "image/*"},
            timeout_sec=PHOTO_TIMEOUT_SEC,
            max_bytes=PHOTO_MAX_BYTES + 1,
        )
    except httpx.HTTPError as exc:
        raise XReaderError(f"tải ảnh lỗi ({type(exc).__name__})") from exc
    if status != 200 or not body:
        raise XReaderError(f"tải ảnh lỗi (HTTP {status})")
    if len(body) > PHOTO_MAX_BYTES:
        raise XReaderError("ảnh lớn quá")
    if ctype and not ctype.lower().startswith("image/"):
        raise XReaderError("link không trả ảnh")
    return body, ext


def thread_markdown(thread: Thread) -> str:
    """Thread dạng Markdown để lưu kho rag/ (không cắt, mỗi bài 1 mục)."""
    first = thread.posts[0]
    who = f"{first.name} (@{first.author})" if first.name else f"@{first.author}"
    lines = [f"Tác giả: {who}"]
    if first.created_at is not None:
        lines.append(f"Đăng lúc: {first.created_at.astimezone(VN_TZ):%H:%M %d/%m/%Y}")
    lines.append(f"Link: {thread.url}")
    parts = ["\n".join(lines)]
    parts += [f"Đang trả lời @{c.author}: {_norm(c.body)}" for c in thread.context]
    total = len(thread.posts)
    for index, post in enumerate(thread.posts, 1):
        body = post.body.strip() or "(bài không có chữ)"
        if post.quote is not None:
            body += f"\n\n> Trích dẫn @{post.quote.author}: {_norm(post.quote.body)}"
        heading = f"## Bài {index}/{total}" if total > 1 else "## Nội dung"
        parts.append(f"{heading}\n\n{body}")
    parts += thread_notes(thread)
    return "\n\n".join(parts)
