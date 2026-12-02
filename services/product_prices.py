"""Tra giá sản phẩm bằng code (/gia): đọc trang TÌM KIẾM của các chuỗi (qua Jina Reader,
như kho khuyến mãi) rồi bóc tên, giá, giá cũ, % giảm từng món - không AI, không Tavily.
services/price_search.search_price gọi hàm này TRƯỚC; không ra món nào khớp thì mới rơi
về đường cũ (Tavily + AI).

=================  ============================================  =========================
Cửa hàng           Trang tìm kiếm (markdown Jina)                Dạng dòng
=================  ============================================  =========================
Thế Giới Di Động   /tim-kiem?key=                                như flash sale MWG
Điện máy Xanh      /tim-kiem?key=                                "Tên **giá₫**giá cũ₫ -x%"
CellphoneS         /catalogsearch/result?q=                      "### Tên [tình trạng] giá đ giá cũ đ"
Hoàng Hà Mobile    /tim-kiem?kwd=                                khối "### [Tên](url)" + giá
=================  ============================================  =========================

Khớp: mọi từ (bỏ dấu) của câu hỏi phải có trong tên món; máy cũ/đã kích hoạt/phụ kiện
(ốp, dán màn hình...) bị bỏ trừ khi câu hỏi nói tới. Mỗi cửa hàng giữ tối đa 2 món rẻ
nhất; 4 cửa hàng tải song song, mỗi trang có trần byte và hạn chót riêng.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import re
from dataclasses import dataclass
from urllib.parse import quote, urljoin
from zoneinfo import ZoneInfo

from core.text_normalize import fold
from services.deals import parsers
from services.deals.collect import SourceError, fetch_jina
from services.deals.format import vnd

logger = logging.getLogger(__name__)
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

STORES: tuple[tuple[str, str, str], ...] = (
    ("tgdd", "Thế Giới Di Động", "https://www.thegioididong.com/tim-kiem?key={q}"),
    ("dmx", "Điện máy Xanh", "https://www.dienmayxanh.com/tim-kiem?key={q}"),
    ("cps", "CellphoneS", "https://cellphones.com.vn/catalogsearch/result?q={q}"),
    ("hh", "Hoàng Hà Mobile", "https://hoanghamobile.com/tim-kiem?kwd={q}"),
)
_STORE_TIMEOUT_SEC = 25.0
_TOTAL_TIMEOUT_SEC = 45.0
_PER_STORE = 2
# Hỏi đúng 1 cửa hàng ("/gia iphone 17 tgdd"): hiện nhiều phiên bản hơn của cửa hàng đó.
_PER_STORE_ONLY = 5
_MAX_LINES = 400
# Món bị bỏ trừ khi câu hỏi có từ đó (đã bỏ dấu).
_USED_WORDS = (
    "cu dep",
    "cu xuoc",
    "cu tray",
    "may cu",
    "da kich hoat",
    "cu,",
    "- cu",
    "like new",
    "trung bay",
    "tbh",
)
_ACCESSORY_WORDS = (
    "op lung",
    "mieng dan",
    "dan man hinh",
    "kinh cuong luc",
    "bao da",
    "cap ",
    "cu sac",
    "sac du phong",
    "pin du phong",
    "tai nghe",
    "day deo",
    "gia do",
    "chan de",
    "tui ",
    "balo",
    "thẻ nhớ",
    "the nho",
)
_STATUS_WORDS = (
    "Sắp về hàng",
    "Hết hàng",
    "Còn hàng",
    "Ngừng kinh doanh",
    "Ngưng kinh doanh",
    "Tạm hết hàng",
)
_PRICE = r"(\d{1,3}(?:\.\d{3})+)\s*[đ₫]"
_CPS_RE = re.compile(
    rf"#{{2,4}}\s*(?P<name>.+?)\s+(?:(?P<status>{'|'.join(_STATUS_WORDS)})\s+)?(?P<price>{_PRICE})"
    rf"(?:\s+(?P<old>{_PRICE}))?"
)
_DMX_RE = re.compile(
    rf"\*\*(?P<price>{_PRICE})\*\*\s*(?:(?P<old>{_PRICE})\s*-(?P<pct>\d{{1,2}})%)?"
)
_HH_HEAD_RE = re.compile(r"^#{2,4}\s*\[([^\]]+)\]\((https?://[^)\s]+)\)")
_HH_PRICE_RE = re.compile(rf"^(?:Từ\s+)?{_PRICE}\s*$")
_HH_PCT_RE = re.compile(r"^-(\d{1,2})%\s*$")


@dataclass(frozen=True)
class Offer:
    store: str  # key
    name: str
    price: int
    url: str
    old_price: int | None = None
    pct: int | None = None
    status: str = ""

    @property
    def label(self) -> str:
        return next((label for key, label, _ in STORES if key == self.store), self.store)


def _vnd(raw: str) -> int:
    return int(re.sub(r"[^\d]", "", raw))


def _pct(price: int, old: int | None) -> int | None:
    if old is None or old <= price:
        return None
    return round((old - price) * 100 / old)


# ─── Bóc từng cửa hàng (thuần code, test offline) ─────────────────────────────


def parse_mwg(markdown: str, base_url: str, store: str) -> list[Offer]:
    """TGDĐ: dòng link như flash sale (services/deals/parsers.mwg_line_product). DMX tìm
    kiếm: 1 link "[alt Tên thông số **giá₫**giá cũ₫ -x%](url)"."""
    out: list[Offer] = []
    text = markdown or ""
    for line in text.splitlines()[: _MAX_LINES * 2]:
        if "đ" not in line and "₫" not in line:
            continue
        product = parsers.mwg_line_product(line, base_url)
        if product is not None:
            out.append(
                Offer(
                    store, product.name, product.price, product.url, product.old_price, product.pct
                )
            )
            continue
        bold = _DMX_RE.search(line)
        link = parsers._MD_LINK_RE.search(parsers._MD_IMAGE_RE.sub(" ", line))
        if not bold or not link:
            continue
        name = parsers.clean_title(link.group(1).split("**", 1)[0])
        name = re.sub(r"\s+(?:Full HD\+|HD\+|2K|4K|QHD).*$", "", name)  # cắt thông số dính sau tên
        if len(name) < 6:
            continue
        price = _vnd(bold.group("price"))
        old = _vnd(bold.group("old")) if bold.group("old") else None
        out.append(
            Offer(store, name, price, urljoin(base_url, link.group(2)), old, _pct(price, old))
        )
    return out


def parse_cps(markdown: str, base_url: str) -> list[Offer]:
    out: list[Offer] = []
    text = parsers._MD_IMAGE_RE.sub(" ", markdown or "")
    for match in parsers._MD_LINK_RE.finditer(text):
        inner, href = match.group(1), match.group(2)
        hit = _CPS_RE.search(inner)
        if not hit:
            continue
        price = _vnd(hit.group("price"))
        old = _vnd(hit.group("old")) if hit.group("old") else None
        name = parsers.clean_title(hit.group("name"))
        if len(name) < 6:
            continue
        out.append(
            Offer(
                "cps",
                name,
                price,
                urljoin(base_url, href),
                old,
                _pct(price, old),
                hit.group("status") or "",
            )
        )
    return out


def parse_hh(markdown: str, base_url: str) -> list[Offer]:
    """Khối: "### [Tên](url)" rồi các dòng "Từ 16.240.000đ", "-29%", "22.990.000đ"."""
    out: list[Offer] = []
    current: tuple[str, str] | None = None
    prices: list[int] = []
    pct: int | None = None

    def flush() -> None:
        if current and prices:
            price = prices[0]
            old = prices[1] if len(prices) > 1 and prices[1] > price else None
            out.append(Offer("hh", current[0], price, current[1], old, pct or _pct(price, old)))

    for line in (markdown or "").splitlines()[: _MAX_LINES * 3]:
        head = _HH_HEAD_RE.match(line.strip())
        if head:
            flush()
            current, prices, pct = (
                (parsers.clean_title(head.group(1)), urljoin(base_url, head.group(2))),
                [],
                None,
            )
            continue
        if current is None:
            continue
        stripped = line.strip()
        price_hit = _HH_PRICE_RE.match(stripped)
        if price_hit and len(prices) < 2:
            prices.append(_vnd(price_hit.group(1)))
            continue
        pct_hit = _HH_PCT_RE.match(stripped)
        if pct_hit:
            pct = int(pct_hit.group(1))
    flush()
    return out


def parse_store(store: str, markdown: str, base_url: str) -> list[Offer]:
    if store in ("tgdd", "dmx"):
        return parse_mwg(markdown, base_url, store)
    if store == "cps":
        return parse_cps(markdown, base_url)
    if store == "hh":
        return parse_hh(markdown, base_url)
    return []


# ─── Khớp câu hỏi, chọn món ──────────────────────────────────────────────────


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[\s/,+-]+", fold(text)) if t]


def matches_query(offer: Offer, query: str) -> bool:
    """Mọi từ của câu hỏi có trong tên món (so chữ đã bỏ dấu; "8gb/128gb" tách thành 2 từ)."""
    name = " " + " ".join(_tokens(offer.name)) + " "
    return all(f" {tok} " in name or tok in name.replace(" ", "") for tok in _tokens(query))


def _wanted(offer: Offer, query: str) -> bool:
    q = fold(query)
    name = fold(offer.name)
    if any(w in name for w in _USED_WORDS) and not any(
        w in q for w in ("cu", "kich hoat", "trung bay")
    ):
        return False
    if any(w in name for w in _ACCESSORY_WORDS) and not any(w in q for w in _ACCESSORY_WORDS):
        return False
    if "ngừng" in (offer.status or "").lower() or "ngưng" in (offer.status or "").lower():
        return False
    return matches_query(offer, query)


def supports(store: str) -> bool:
    """Cửa hàng có đường tra giá bằng code (khoá trùng services/retail_stores)."""
    return any(key == store for key, _, _ in STORES)


def _stores(only: str | None) -> list[tuple[str, str, str]]:
    return [s for s in STORES if only is None or s[0] == only]


def pick(offers: list[Offer], query: str, per_store: int = _PER_STORE) -> list[Offer]:
    """Món khớp câu hỏi, mỗi cửa hàng tối đa ``per_store`` món rẻ nhất, xếp rẻ -> đắt."""
    chosen: list[Offer] = []
    for store, _, _ in STORES:
        mine = sorted(
            (o for o in offers if o.store == store and _wanted(o, query)), key=lambda o: o.price
        )
        seen: set[str] = set()
        for offer in mine:
            if offer.name in seen:
                continue
            seen.add(offer.name)
            chosen.append(offer)
            if len([c for c in chosen if c.store == store]) >= per_store:
                break
    return sorted(chosen, key=lambda o: o.price)


async def _fetch_store(store: str, url: str) -> list[Offer]:
    body = await asyncio.wait_for(fetch_jina(url), _STORE_TIMEOUT_SEC)
    return parse_store(store, body.decode("utf-8", "replace"), url)


async def search(query: str, only: str | None = None) -> tuple[list[Offer], list[str]]:
    """(món khớp đã chọn, cửa hàng lỗi). ``only``: chỉ tra 1 cửa hàng (khoá trong STORES).
    Không raise."""
    query = " ".join((query or "").split())[:80]
    stores = _stores(only)
    if not query or not stores:
        return [], []
    q = quote(query)
    tasks = [_fetch_store(store, url.format(q=q)) for store, _, url in stores]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    offers: list[Offer] = []
    failed: list[str] = []
    for (store, label, _), result in zip(stores, results, strict=True):
        if isinstance(result, BaseException):
            if isinstance(result, asyncio.CancelledError):
                raise result
            failed.append(label)
            logger.info("product_prices: %s lỗi: %r", store, result)
            continue
        offers.extend(result)
    return pick(offers, query, _PER_STORE if only is None else _PER_STORE_ONLY), failed


def format_offers(
    query: str,
    offers: list[Offer],
    failed: list[str],
    now: dt.datetime | None = None,
    only: str | None = None,
) -> str:
    now = now or dt.datetime.now(VN_TZ)
    if only is not None and offers:
        lines = [f'💰 Giá "{query}" ở {offers[0].label} lúc {now:%H:%M %d/%m} - em tra thẳng web:']
    else:
        lines = [f'💰 Giá "{query}" lúc {now:%H:%M %d/%m} - em tra thẳng trang các cửa hàng:']
    for offer in offers:
        detail = ", ".join(
            x
            for x in (
                f"-{offer.pct}%" if offer.pct else "",
                f"cũ {vnd(offer.old_price)}" if offer.old_price else "",
                offer.status.lower() if offer.status and "còn" not in offer.status.lower() else "",
            )
            if x
        )
        head = f"🏨 {offer.label} — {vnd(offer.price)}" + (f" ({detail})" if detail else "")
        lines.append(f"{head}\n   {offer.name}\n   {offer.url}")
    cheapest = offers[0]
    if only is None:
        lines.append(f"🔥 Rẻ nhất: {cheapest.label} {vnd(cheapest.price)} ({cheapest.name}).")
    elif len(offers) > 1:
        lines.append(f"🔥 Rẻ nhất ở đây: {vnd(cheapest.price)} ({cheapest.name}).")
    missing = [label for _, label, _ in _stores(only) if label not in {o.label for o in offers}]
    notes = []
    if missing:
        notes.append("không thấy món khớp ở " + ", ".join(m for m in missing if m not in failed))
    if failed:
        notes.append("chưa đọc được " + ", ".join(failed))
    tail = "; ".join(n for n in notes if not n.endswith("ở "))
    lines.append(
        "(Giá niêm yết trên web, chưa gồm ưu đãi thẻ/thành viên, có thể đổi theo chi nhánh"
        + (f"; {tail}" if tail else "")
        + ".)"
    )
    return "\n".join(lines)


async def lookup(query: str, only: str | None = None) -> str | None:
    """Chuỗi trả lời /gia bằng code; None khi không cửa hàng nào có món khớp (``only``: chỉ
    tra 1 cửa hàng, cửa hàng không có trong STORES thì None ngay). Chạy trong
    hạn chót của lượt (ai.timeouts.bounded): hết giờ lượt thì TurnTimeoutError như mọi
    lời gọi khác của /gia; riêng trần _TOTAL_TIMEOUT_SEC của bước này hết thì trả None."""
    from ai import timeouts

    try:
        offers, failed = await timeouts.bounded(
            lambda: search(query, only), own_timeout=_TOTAL_TIMEOUT_SEC
        )
    except asyncio.TimeoutError:
        logger.info("product_prices: quá hạn khi tra %r.", query)
        return None
    except SourceError:
        return None
    if not offers:
        return None
    return format_offers(query, offers, failed, only=only)
