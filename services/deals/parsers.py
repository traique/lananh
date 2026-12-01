"""Bóc link + tiêu đề khuyến mãi từ HTML, markdown (Jina Reader) hoặc RSS - thuần
code, không mạng, không AI (test bằng mẫu ở test/data/deals/).

Một bộ lọc chung cho mọi định dạng: mỗi link ứng viên (url, tiêu đề) được giữ khi URL
khớp ``Source.item_re`` và tiêu đề đủ dài sau khi dọn (bỏ đuôi "1 ngày trước",
"31/12/2021 969150", phần "THỂ LỆ CHƯƠNG TRÌNH ..." dính sau tiêu đề WordPress...).
Cùng 1 URL xuất hiện nhiều lần (ảnh + chữ, slider + danh sách) thì giữ tiêu đề dài nhất.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass
from urllib.parse import urljoin

from core import urls
from services.deals.sources import KIND_RSS, Source

_MAX_TITLE = 150
_MIN_TITLE = 16
_MAX_SUMMARY = 240
_MAX_ITEMS_PER_SOURCE = 20

# "… 1 ngày trước", "… 22 giờ trước 195", "… 31/12/2021 969150", "… 30/11/2026 30/11/2026".
_TRAILING_META_RE = re.compile(
    r"(?:\s+(?:\d{1,2}/\d{1,2}/\d{4}|\d+\s+(?:giờ|ngày|phút|tuần|tháng)\s+trước|\d{3,}))+\s*$"
)
# Nguyễn Kim: "TIÊU ĐỀ 05/10/2026 Nhằm mang đến..." - mô tả dính sau ngày đăng.
_DATE_THEN_TEXT_RE = re.compile(r"\s+\d{1,2}/\d{1,2}/\d{4}\s+.*$")
# WordPress (Vạn Hạnh): "TIÊU ĐỀ THỂ LỆ CHƯƠNG TRÌNH ... Tên chương trình: ..."
_RULES_TAIL_RE = re.compile(
    r"\s+(?:THỂ LỆ CHƯƠNG TRÌNH|Thể lệ chương trình|Tên chương trình|Thời gian khuyến mãi)\b.*$",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^#+\s*")
_WS_RE = re.compile(r"\s+")
# Tiêu đề chung chung của link điều hướng (đã bỏ dấu, chữ thường).
_GENERIC_TITLES = frozenset(
    {
        "xem tat ca",
        "xem them",
        "khuyen mai",
        "tin khuyen mai",
        "chuong trinh khuyen mai",
        "uu dai",
        "trang chu",
        "xem chi tiet",
    }
)

_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\[\]]*)\]\((https?://[^\s)]+)(?:\s+\"([^\"]*)\")?\)")
_MD_IMAGE_ALT_NOISE_RE = re.compile(r"^Image \d+(?::\s*)?")
_BLOCK_TAG_RE = re.compile(r"</?(?:p|br|li|div|tr|h\d)\b[^>]*>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Candidate:
    url: str
    title: str
    summary: str = ""
    published: dt.datetime | None = None


def clean_title(raw: str) -> str:
    text = _WS_RE.sub(" ", (raw or "").replace("\xa0", " ")).strip()
    text = _HEADING_RE.sub("", text).strip(" -–|")
    text = _RULES_TAIL_RE.sub("", text)
    text = _TRAILING_META_RE.sub("", text)
    if len(_DATE_THEN_TEXT_RE.sub("", text)) >= _MIN_TITLE:
        text = _DATE_THEN_TEXT_RE.sub("", text)
    text = text.strip(" -–|:")
    return text[:_MAX_TITLE].rstrip()


def _strip_tags(html: str) -> str:
    """Mô tả RSS dạng HTML -> chữ thuần: thẻ khối thành khoảng trắng, thẻ inline bỏ hẳn
    ("<b>Xiaomi</b>." không thành "Xiaomi .")."""
    text = _BLOCK_TAG_RE.sub(" ", html or "")
    return _WS_RE.sub(" ", _TAG_RE.sub("", text)).strip()


def _image_alt(alt: str) -> str:
    """Alt ảnh trong markdown Jina: "Image 285: Tiêu đề" -> "Tiêu đề"; "Image 7" -> ""."""
    cleaned = _MD_IMAGE_ALT_NOISE_RE.sub("", alt or "").strip()
    return cleaned


def links_from_markdown(markdown: str, base_url: str) -> list[tuple[str, str]]:
    """[(url, tiêu đề)] từ markdown Jina Reader. Ảnh lồng trong link được thay bằng alt
    (bỏ "Image N"); tiêu đề ưu tiên thuộc tính title của link, rồi tới chữ trong link."""
    out: list[tuple[str, str]] = []
    text = _MD_IMAGE_RE.sub(lambda m: " " + _image_alt(m.group(1)) + " ", markdown or "")
    for match in _MD_LINK_RE.finditer(text):
        inner, href, title_attr = match.group(1), match.group(2), match.group(3)
        url = urljoin(base_url, href.strip())
        for title in (title_attr or "", inner):
            if clean_title(title):
                out.append((url, title))
                break
    return out


def links_from_html(html: bytes | str, base_url: str) -> list[tuple[str, str]]:
    """[(url, tiêu đề)] từ HTML: mỗi thẻ <a href> cho 1 mục với chữ trong thẻ và 1 mục
    với alt ảnh (nếu có) - bộ lọc sau chọn tiêu đề dài nhất cho mỗi URL."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    out: list[tuple[str, str]] = []
    for anchor in soup.find_all("a", href=True):
        href = str(anchor.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        url = urljoin(base_url, href)
        text = anchor.get_text(" ", strip=True)
        if text:
            out.append((url, text))
        for img in anchor.find_all("img"):
            alt = str(img.get("alt") or "").strip()
            if alt:
                out.append((url, alt))
        title_attr = str(anchor.get("title") or "").strip()
        if title_attr:
            out.append((url, title_attr))
    return out


def _entry_time(entry) -> dt.datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    try:
        return dt.datetime.fromtimestamp(calendar.timegm(parsed), dt.timezone.utc)
    except (OverflowError, TypeError, ValueError):
        return None


def items_from_rss(content: bytes) -> list[Candidate]:
    import feedparser

    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError("không phải feed RSS/Atom hợp lệ")
    out: list[Candidate] = []
    for entry in parsed.entries[:_MAX_ITEMS_PER_SOURCE]:
        link = str(entry.get("link") or "").strip()
        title = str(entry.get("title") or "")
        if not link or not title:
            continue
        summary = _strip_tags(str(entry.get("summary") or ""))[:_MAX_SUMMARY]
        out.append(Candidate(link, title, summary, _entry_time(entry)))
    return out


def _accept(source: Source, url: str) -> str:
    """URL chuẩn hoá nếu là link 1 bài khuyến mãi của nguồn này, rỗng nếu không."""
    normalized = urls.normalize_url(url)
    if not normalized or normalized == urls.normalize_url(source.url):
        return ""
    return normalized if source.item_re.match(normalized) else ""


_NOISE_PREFIXES = ("img ", "thumb ", "banner ", "logo", "icon ", "image ")


def _usable_title(title: str) -> str:
    from core.text_normalize import fold

    cleaned = clean_title(title)
    folded = fold(cleaned)
    if len(cleaned) < _MIN_TITLE or folded in _GENERIC_TITLES:
        return ""
    if folded.startswith(_NOISE_PREFIXES):
        return ""
    return cleaned


def _best_title(titles: list[str]) -> str:
    """Tiêu đề dài nhất; nhưng nếu 1 bản ngắn hơn là ĐẦU của bản dài (bản dài dính thêm
    tên tác giả, "4 ngày trước", sapo...) thì lấy bản ngắn nhất như vậy."""
    longest = max(titles, key=len)
    low = longest.casefold()
    prefixes = [t for t in titles if t is not longest and low.startswith(t.casefold())]
    return min(prefixes, key=len) if prefixes else longest


def extract(source: Source, body: bytes | str, fmt: str) -> list[Candidate]:
    """Ứng viên của 1 nguồn từ nội dung đã tải. ``fmt``: "html" | "markdown" | "rss".
    Mỗi URL 1 ứng viên (tiêu đề dài nhất), theo thứ tự xuất hiện, trần
    ``_MAX_ITEMS_PER_SOURCE``."""
    if fmt == KIND_RSS:
        raw_items = items_from_rss(body if isinstance(body, bytes) else body.encode("utf-8"))
        pairs = [(c.url, c.title) for c in raw_items]
        extra = {urls.normalize_url(c.url): c for c in raw_items}
    else:
        text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
        pairs = (
            links_from_markdown(text, source.url)
            if fmt == "markdown"
            else links_from_html(text, source.url)
        )
        extra = {}
    titles: dict[str, list[str]] = {}
    for url, title in pairs:
        normalized = _accept(source, url)
        if not normalized:
            continue
        cleaned = _usable_title(title)
        if not cleaned:
            continue
        titles.setdefault(normalized, []).append(cleaned)
    out: list[Candidate] = []
    for normalized, found in list(titles.items())[:_MAX_ITEMS_PER_SOURCE]:
        meta = extra.get(normalized)
        out.append(
            Candidate(
                normalized,
                _best_title(found),
                meta.summary if meta else "",
                meta.published if meta else None,
            )
        )
    return out
