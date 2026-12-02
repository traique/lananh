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


def _unrepeat(text: str) -> str:
    """ "Tiêu đề Tiêu đề" (alt ảnh + chữ cùng nội dung) -> "Tiêu đề"."""
    half = len(text) // 2
    if (
        len(text) >= 24
        and " " in text[half - 1 : half + 1]
        and text[:half].strip().casefold() == text[half:].strip().casefold()
    ):
        return text[:half].strip()
    return text


def clean_title(raw: str) -> str:
    text = _WS_RE.sub(" ", (raw or "").replace("\xa0", " ")).strip()
    text = _unrepeat(_HEADING_RE.sub("", text).strip(" -–|"))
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


_ALT_MARK_RE = re.compile(r"\x01(.*?)\x02")


def _split_link_text(inner: str) -> tuple[str, list[str]]:
    """Chữ trong link (đã bỏ ảnh) và các alt ảnh lồng trong link (bỏ "Image N")."""
    alts = [alt for alt in _ALT_MARK_RE.findall(inner) if alt]
    return _ALT_MARK_RE.sub(" ", inner), alts


def links_from_markdown(markdown: str, base_url: str) -> list[tuple[str, str]]:
    """[(url, tiêu đề)] từ markdown Jina Reader: mỗi link cho tối đa 3 ứng viên - thuộc
    tính title, chữ trong link (không gồm alt ảnh), alt ảnh lồng trong link - bộ lọc sau
    chọn (alt bằng tiêu đề không bị nối đôi thành "Tiêu đề Tiêu đề")."""
    out: list[tuple[str, str]] = []
    text = _MD_IMAGE_RE.sub(lambda m: f"\x01{_image_alt(m.group(1))}\x02", markdown or "")
    for match in _MD_LINK_RE.finditer(text):
        inner, href, title_attr = match.group(1), match.group(2), match.group(3)
        url = urljoin(base_url, href.strip())
        rest, alts = _split_link_text(inner)
        for title in (title_attr or "", rest, *alts):
            if clean_title(title):
                out.append((url, title))
    return out


# ─── Sản phẩm kèm giá (flash sale, trang chiến dịch) ─────────────────────────

_PRICE_RE = re.compile(r"^\s*(\d{1,3}(?:\.\d{3})+)\s*[đ₫]\s*$")
_OLD_PRICE_RE = re.compile(r"^\s*~~(\d{1,3}(?:\.\d{3})+)\s*[đ₫]~~\s*-(\d{1,2})%\s*$")
# Điện Máy Chợ Lớn: "### Tên 3.599.000₫ -36% 5.590.000 ₫ Quà ..." trong 1 link.
_INLINE_PRODUCT_RE = re.compile(
    r"#{2,4}\s*(?P<name>.+?)\s+(?P<price>\d{1,3}(?:\.\d{3})+)\s*[đ₫]\s*-(?P<pct>\d{1,2})%"
    r"\s*(?P<old>\d{1,3}(?:\.\d{3})+)\s*[đ₫]"
)
_MIN_PRODUCT_NAME = 6
_MAX_PRODUCTS_PER_SOURCE = 40
_PRICE_RANGE = (20_000, 500_000_000)


@dataclass(frozen=True)
class Product:
    url: str
    name: str
    price: int
    old_price: int | None  # None: không ghi giá cũ (không giảm)
    pct: int | None


def _vnd(raw: str) -> int:
    return int(raw.replace(".", ""))


def _product(url: str, name: str, price: int, old: int | None, pct: int | None) -> Product | None:
    name = clean_title(name)
    if len(name) < _MIN_PRODUCT_NAME or not _PRICE_RANGE[0] <= price <= _PRICE_RANGE[1]:
        return None
    if old is not None and (old <= price or not pct or not 1 <= pct <= 99):
        old, pct = None, None
    return Product(url, name[:_MAX_TITLE], price, old, pct)


def mwg_line_product(line: str, base_url: str) -> Product | None:
    """1 dòng markdown Jina của trang MWG (TGDĐ, DMX - flash sale, tìm kiếm): "[Tên](url
    "Tên")[thông số](url)[7.490.000đ](url)[~~7.990.000đ~~-6%](url)". Không có giá thì None;
    không có giá cũ thì old_price/pct = None."""
    links = [
        (m.group(1), urljoin(base_url, m.group(2).strip()), m.group(3))
        for m in _MD_LINK_RE.finditer(_MD_IMAGE_RE.sub(" ", line))
    ]
    if not links:
        return None
    name = next((t for _, _, t in links if t), None) or next(
        (inner for inner, _, _ in links if len(clean_title(inner)) >= _MIN_PRODUCT_NAME), None
    )
    price = next((m for inner, _, _ in links if (m := _PRICE_RE.match(inner))), None)
    old = next((m for inner, _, _ in links if (m := _OLD_PRICE_RE.match(inner))), None)
    if not name or not price:
        return None
    return _product(
        links[0][1],
        name,
        _vnd(price.group(1)),
        _vnd(old.group(1)) if old else None,
        int(old.group(2)) if old else None,
    )


def products_from_markdown(markdown: str, base_url: str) -> list[Product]:
    """Sản phẩm đang giảm từ markdown Jina của trang flash sale/chiến dịch. Hai dạng:

    - MWG (TGDĐ, DMX): trên 1 dòng "[Tên](url "Tên")[thông số](url)[7.490.000đ](url)
      [~~7.990.000đ~~-6%](url)" - tên lấy ở link có thuộc tính title.
    - Chợ Lớn: 1 link gồm "### Tên 3.599.000₫ -36% 5.590.000 ₫ ...".
    Sản phẩm không ghi giá cũ/% giảm thì bỏ (không phải deal)."""
    out: list[Product] = []
    seen: set[str] = set()
    text = _MD_IMAGE_RE.sub(" ", markdown or "")
    for line in text.splitlines():
        if "đ" not in line and "₫" not in line:
            continue
        found = mwg_line_product(line, base_url)
        if found is not None and found.old_price is None:
            found = None  # không giảm giá: không phải deal
        if found is None:
            for m in _MD_LINK_RE.finditer(line):
                inline = _INLINE_PRODUCT_RE.search(m.group(1))
                if inline:
                    found = _product(
                        urljoin(base_url, m.group(2).strip()),
                        m.group(3) or inline.group("name"),
                        _vnd(inline.group("price")),
                        _vnd(inline.group("old")),
                        int(inline.group("pct")),
                    )
                    break
        if found is None or found.url in seen:
            continue
        seen.add(found.url)
        out.append(found)
        if len(out) >= _MAX_PRODUCTS_PER_SOURCE:
            break
    return out


def extract_products(source: Source, body: bytes | str) -> list[Product]:
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    products = [p for p in products_from_markdown(text, source.url) if _accept(source, p.url)]
    return [Product(_accept(source, p.url), p.name, p.price, p.old_price, p.pct) for p in products]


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
