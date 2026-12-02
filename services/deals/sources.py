"""Danh bạ nguồn khuyến mãi (services/deals): mỗi nguồn 1 trang/feed công khai, đọc
bằng code, không AI. Khảo sát 01/12/2026 (xem docs/ke-hoach-khuyen-mai.md mục 3):

- ``html``: tải HTML trực tiếp (trình duyệt UA), lấy link + tiêu đề từ thẻ <a>; lỗi thì
  rơi xuống Jina Reader (cùng URL, dạng markdown) - cùng bộ lọc ``item_re``.
- ``jina``: trang chặn IP máy chủ hoặc render JS (MWG, Sforum, Vạn Hạnh): đọc qua
  https://r.jina.ai/ (markdown) trước, Jina lỗi thì vẫn thử trực tiếp - như
  services/article_reader (IP Render có thể khác IP lúc khảo sát).
- ``rss``: feed WordPress của chuyên mục khuyến mãi (Hoàng Hà, Lotte Mart).

``item_re`` khớp URL đã chuẩn hoá của 1 bài khuyến mãi (bỏ link menu, phân trang,
chuyên mục). ``all_promos``: mọi mục của trang đều là khuyến mãi (không cần từ khoá
giảm/ưu đãi/voucher... trong tiêu đề - services/deals/rank.py).

Không có trong danh bạ (đã thử, không đọc được bằng code): AEON Mall (Cloudflare chặn
cả Jina), Crescent Mall (bài chỉ có ảnh, không tiêu đề), GO!/Big C (catalogue ảnh),
FPT Shop (403). Tắt bớt nguồn bằng DEALS_SOURCES=dmx,tgdd,... (trống = tất cả).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from services import retail_stores

GROUP_DIEN_MAY = "dien_may"
GROUP_TTTM = "tttm"
GROUP_LABELS = {
    GROUP_DIEN_MAY: "Điện máy, điện thoại",
    GROUP_TTTM: "Trung tâm thương mại (TP.HCM)",
}
GROUP_ICONS = {GROUP_DIEN_MAY: "📱", GROUP_TTTM: "🏬"}
# Cách gọi nhóm trong lệnh /khuyenmai (đã bỏ dấu).
GROUP_ALIASES = {
    GROUP_DIEN_MAY: ("dien may", "dienmay", "dien thoai", "dientu", "dien tu", "do dien"),
    GROUP_TTTM: ("tttm", "mall", "trung tam thuong mai", "trungtam", "sieu thi"),
}

KIND_HTML, KIND_JINA, KIND_RSS = "html", "jina", "rss"


ITEMS_PROMO, ITEMS_PRODUCT = "promo", "product"


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    group: str
    kind: str
    url: str
    item_re: re.Pattern[str]
    all_promos: bool = False
    aliases: tuple[str, ...] = ()
    note: str = ""
    # "promo": trang liệt kê chương trình/bài khuyến mãi (tiêu đề + link);
    # "product": trang flash sale/chiến dịch có từng sản phẩm kèm giá sau giảm, giá cũ, % giảm.
    items: str = ITEMS_PROMO

    @property
    def domain(self) -> str:
        return re.sub(r"^https?://(www\.)?", "", self.url).split("/", 1)[0]


def _src(
    key,
    label,
    group,
    kind,
    url,
    pattern,
    *,
    all_promos=False,
    aliases=(),
    note="",
    items=ITEMS_PROMO,
):
    return Source(
        key, label, group, kind, url, re.compile(pattern), all_promos, aliases, note, items
    )


# fmt: off
SOURCES: tuple[Source, ...] = (
    # ── Điện máy, điện thoại ──
    _src("dmx", "Điện máy Xanh", GROUP_DIEN_MAY, KIND_JINA,
         "https://www.dienmayxanh.com/khuyen-mai",
         r"^https://(?:www\.)?dienmayxanh\.com/khuyen-mai/[a-z0-9-]+-\d+$",
         all_promos=True, aliases=("dien may xanh", "dmx"),
         note="trang Tin khuyến mãi; chặn IP máy chủ nên đọc qua Jina"),
    _src("tgdd", "Thế Giới Di Động", GROUP_DIEN_MAY, KIND_JINA,
         "https://www.thegioididong.com/tin-tuc/tin-khuyen-mai/31",
         r"^https://(?:www\.)?thegioididong\.com/tin-tuc/[a-z0-9-]+-\d+$",
         aliases=("the gioi di dong", "tgdd", "tgdđ"),
         note="chuyên mục Tin khuyến mãi (trang /khuyen-mai render JS)"),
    _src("cholon", "Điện Máy Chợ Lớn", GROUP_DIEN_MAY, KIND_HTML,
         "https://dienmaycholon.com/tin-khuyen-mai",
         r"^https://(?:www\.)?dienmaycholon\.com/(?:tin-)?khuyen-mai/[a-z0-9-]+$",
         aliases=("cho lon", "cholon", "dien may cho lon")),
    _src("nguyenkim", "Nguyễn Kim", GROUP_DIEN_MAY, KIND_HTML,
         "https://www.nguyenkim.com/blog/khuyen-mai-dich-vu-nguyen-kim",
         r"^https://(?:www\.)?nguyenkim\.com/[a-z0-9-]+-[A-Z]{4}\d{4}\.b$",
         aliases=("nguyen kim", "nguyenkim", "nk")),
    _src("cellphones", "CellphoneS", GROUP_DIEN_MAY, KIND_JINA,
         "https://cellphones.com.vn/sforum/khuyen-mai-soc",
         r"^https://(?:www\.)?cellphones\.com\.vn/sforum/[a-z0-9-]+$",
         aliases=("cellphones", "cellphone", "cps", "sforum"),
         note="Sforum mục Khuyến mãi sốc (flash sale theo buổi)"),
    _src("hoangha", "Hoàng Hà Mobile", GROUP_DIEN_MAY, KIND_RSS,
         "https://hoanghamobile.com/tin-tuc/category/khuyen-mai/feed/",
         r"^https://(?:www\.)?hoanghamobile\.com/tin-tuc/[a-z0-9-]+",
         aliases=("hoang ha", "hoangha", "hh"),
         note="feed chuyên mục Khuyến mãi (lẫn tin sự kiện nên vẫn lọc từ khoá)"),
    # ── Sản phẩm đang giảm giá (giá sau giảm, giá cũ, % giảm từng món) ──
    _src("tgdd_flash", "Thế Giới Di Động", GROUP_DIEN_MAY, KIND_JINA,
         "https://www.thegioididong.com/flashsale",
         r"^https://(?:www\.)?thegioididong\.com/[a-z0-9-]+/[a-z0-9-]+(?:\?code=\d+)?$",
         aliases=("tgdd flash", "flash sale tgdd"), items=ITEMS_PRODUCT,
         note="flash sale: từng sản phẩm kèm giá; chặn IP máy chủ nên đọc qua Jina"),
    _src("dmx_flash", "Điện máy Xanh", GROUP_DIEN_MAY, KIND_JINA,
         "https://www.dienmayxanh.com/flashsale",
         r"^https://(?:www\.)?dienmayxanh\.com/[a-z0-9-]+/[a-z0-9-]+(?:\?code=\d+)?$",
         aliases=("dmx flash", "flash sale dmx"), items=ITEMS_PRODUCT,
         note="flash sale: từng sản phẩm kèm giá; đọc qua Jina"),
    _src("cholon_sale", "Điện Máy Chợ Lớn", GROUP_DIEN_MAY, KIND_JINA,
         "https://dienmaycholon.com/khuyen-mai",
         r"^https://(?:www\.)?dienmaycholon\.com/[a-z0-9-]+/[a-z0-9-]+$",
         aliases=("cho lon sale",), items=ITEMS_PRODUCT,
         note="/khuyen-mai chuyển tới chiến dịch đang chạy, sản phẩm kèm giá; HTML trực tiếp "
         "không có giá (JS) nên đọc qua Jina"),
    # ── Trung tâm thương mại TP.HCM ──
    _src("vincom", "Vincom", GROUP_TTTM, KIND_HTML,
         "https://vincom.com.vn/uu-dai",
         r"^https://(?:www\.)?vincom\.com\.vn/promotion/[a-z0-9-]+$",
         all_promos=True, aliases=("vincom",)),
    _src("lotte", "Lotte Mart", GROUP_TTTM, KIND_HTML,
         "https://lottemart.com.vn/khuyen-mai-gian-hang/",
         r"^https://(?:www\.)?lottemart\.com\.vn/chi-nhanh-lotte-mart/[a-z0-9-]+$",
         all_promos=True, aliases=("lotte", "lotte mart", "lottemart"),
         note="khuyến mãi gian hàng"),
    _src("lotte_tin", "Lotte Mart (ưu đãi thẻ, sự kiện)", GROUP_TTTM, KIND_RSS,
         "https://lottemart.com.vn/category/tin-tuc/uu-dai-tu-lotte-mart/feed/",
         r"^https://(?:www\.)?lottemart\.com\.vn/[a-z0-9-]+",
         aliases=("lotte tin",)),
    _src("gigamall", "Gigamall", GROUP_TTTM, KIND_HTML,
         "https://gigamall.com.vn/vn/khuyen-mai-su-kien/khuyen-mai/",
         r"^https://(?:www\.)?gigamall\.com\.vn/vn/khuyen-mai-su-kien/khuyen-mai/[a-z0-9-]+$",
         all_promos=True, aliases=("gigamall", "giga")),
    _src("vanhanh", "Vạn Hạnh Mall", GROUP_TTTM, KIND_JINA,
         "https://vanhanhmall.com/uu-dai-vhm/",
         r"^https://(?:www\.)?vanhanhmall\.com/[a-z0-9-]+$",
         aliases=("van hanh", "vanhanh", "vhm"),
         note="chặn IP máy chủ nên đọc qua Jina"),
)
# fmt: on
_BY_KEY = {s.key: s for s in SOURCES}


def enabled_sources() -> list[Source]:
    """Theo DEALS_SOURCES (csv key, trống = tất cả); key lạ bị bỏ qua."""
    raw = os.getenv("DEALS_SOURCES", "").strip()
    if not raw:
        return list(SOURCES)
    wanted = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return [s for s in SOURCES if s.key in wanted]


def by_key(key: str) -> Source | None:
    return _BY_KEY.get(key)


def find_source(folded: str) -> Source | None:
    """Nguồn theo tên gõ trong lệnh (đã bỏ dấu, chữ thường)."""
    folded = " ".join(folded.split())
    for source in SOURCES:
        if folded == source.key or folded in source.aliases:
            return source
    return None


def sources_for_label(label: str) -> list[Source]:
    """Mọi nguồn cùng nhãn (vd Thế Giới Di Động: bài khuyến mãi + flash sale)."""
    return [s for s in SOURCES if s.label == label]


# Khoá services/retail_stores -> nguồn khuyến mãi: nhận thêm tên viết liền và tên miền
# ("/khuyenmai samsung dienmayxanh", "/khuyenmai dienmaycholon.com tủ lạnh").
_STORE_SOURCES = {
    "dmx": "dmx",
    "tgdd": "tgdd",
    "cholon": "cholon",
    "nguyenkim": "nguyenkim",
    "cps": "cellphones",
    "hh": "hoangha",
}


def _filter_names() -> list[tuple[str, tuple[Source | None, str | None]]]:
    names: list[tuple[str, tuple[Source | None, str | None]]] = []
    for source in SOURCES:
        for alias in (source.key, *source.aliases):
            names.append((alias, (source, None)))
    for store_key, source_key in _STORE_SOURCES.items():
        store = retail_stores.by_key(store_key)
        for alias in store.names if store else ():
            names.append((alias, (_BY_KEY[source_key], None)))
    for group, aliases in GROUP_ALIASES.items():
        for alias in (group, *aliases):
            names.append((alias, (None, group)))
    return names


_FILTER_NAMES = _filter_names()


def split_filter(text: str) -> tuple[Source | None, str | None, str, str]:
    """(nguồn, nhóm, từ khoá đã bỏ dấu, từ khoá đúng chữ gõ): "dmx máy lạnh" -> (dmx, None,
    "may lanh", "máy lạnh"); "samsung dienmayxanh" -> (dmx, None, "samsung", "samsung");
    "tttm voucher" -> (None, tttm, ...); "iphone" -> (None, None, "iphone", "iphone").
    Tên nguồn/nhóm đứng ĐẦU hoặc CUỐI, là từ trọn vẹn; tên dài được thử trước; tên ở cuối
    bỏ luôn từ nối trước nó ("samsung ở dmx")."""
    hit, rest, rest_folded = retail_stores.split_names(text, _FILTER_NAMES)
    source, group = hit if hit is not None else (None, None)
    return source, group, " ".join(rest_folded), " ".join(rest)


def find_group(folded: str) -> str | None:
    folded = " ".join(folded.split())
    for group, aliases in GROUP_ALIASES.items():
        if folded == group or folded in aliases:
            return group
    return None
