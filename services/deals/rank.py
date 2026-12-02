"""Lọc và xếp hạng deal bằng code (không AI): tiêu đề phải có dấu hiệu khuyến mãi (trừ
nguồn ``all_promos``), bỏ bài không phải khuyến mãi (khai trương, tuyển dụng, cảnh báo
lừa đảo...), đọc % giảm, chấm điểm "hot" tất định để chọn top và lọc theo từ khoá."""

from __future__ import annotations

import datetime as dt
import re

from core.text_normalize import fold
from services.deals.parsers import Candidate
from services.deals.sources import Source

# Dấu hiệu khuyến mãi (so trên chữ đã bỏ dấu, chữ thường).
PROMO_WORDS: tuple[str, ...] = (
    "giam",
    "uu dai",
    "khuyen mai",
    "voucher",
    "sale",
    "deal",
    "tang ",
    "tang,",
    "qua tang",
    "gia soc",
    "hoan tien",
    "hoan 1",
    "mua 1 tang 1",
    "mua 2",
    "0d",
    "0 dong",
    "tra gop 0",
    "tra cham 0",
    "flash",
    "ma giam",
    "sap gia",
    "gia hoi",
    "chi tu",
    "dong gia",
    "black friday",
    "thu cu doi moi",
    "doi cu",
    "1 doi 1",
    "mien phi",
    "cashback",
    "combo",
    "san ",
    "gia tot",
    "re hon",
    "trung thuong",
    "boc tham",
    "tri an",
    "le hoi",
    "pmh",
    "phieu mua hang",
    "nhan ngay",
    "co hoi trung",
    "gia re",
    "sieu deal",
    "dai tiec",
)
# Từ "hot": cộng điểm thêm.
HOT_WORDS: tuple[str, ...] = (
    "flash sale",
    "voucher",
    "ma giam",
    "0d",
    "0 dong",
    "sap gia",
    "gia soc",
    "black friday",
    "hoan tien",
    "mua 1 tang 1",
    "12.12",
    "11.11",
    "sale",
    "deal",
    "tra gop 0",
    "tra cham 0",
)
# Không phải khuyến mãi dù nằm ở mục khuyến mãi.
EXCLUDE_WORDS: tuple[str, ...] = (
    "khai truong",
    "tuyen dung",
    "cho thue mat bang",
    "canh bao",
    "lua dao",
    "gia mao",
    "ra mat app",
    "dich vu thu ho",
    "huong dan dang ky",
    "chinh sach",
    "thong bao ve hang",
    "tai sao",
    "ban thac mac",
    "huong dan",
    "vay tien",
    "vay tieu dung",
    "dang ky vay",
    "bhyt",
    "bhxh",
    "chinh sach bao hanh",
    "chuong trinh bao hanh",
)
_YEAR_RE = re.compile(r"\b(20\d{2})\b")
# Ưu đãi gắn với thẻ ngân hàng cụ thể: ít người dùng được -> trừ điểm nhẹ.
_BANK_WORDS: tuple[str, ...] = ("the tin dung", "ngan hang", "the thanh toan", "mastercard", "visa")

_PCT_RE = re.compile(r"(\d{1,2})\s*%")
_PCT_RANGE_RE = re.compile(r"(\d{1,2})\s*[-–]\s*(\d{1,2})\s*%")

MAX_PER_SOURCE = 3
_RECENT_BONUS_HOURS = 24


def is_promo(title: str, source: Source | None = None) -> bool:
    low = fold(title or "")
    if not low or any(word in low for word in EXCLUDE_WORDS):
        return False
    if source is not None and source.all_promos:
        return True
    return any(word in low for word in PROMO_WORDS)


def is_stale(title: str, now: dt.datetime) -> bool:
    """Tiêu đề ghi năm cũ ("tháng 6/2023"): trang liệt kê cả chương trình đã qua."""
    years = [int(y) for y in _YEAR_RE.findall(title or "")]
    return bool(years) and max(years) < now.year


def discount_pct(title: str) -> int | None:
    """% giảm lớn nhất trong tiêu đề ("giảm đến 50%", "sale 20 – 30%", "-6%"); None nếu
    không có. 100% ("giảm 100%") hiếm và thường là câu quảng cáo: kẹp ở 99."""
    values = [int(m.group(2)) for m in _PCT_RANGE_RE.finditer(title or "")]
    values += [int(m.group(1)) for m in _PCT_RE.finditer(title or "")]
    values = [v for v in values if 1 <= v <= 99]
    return max(values) if values else None


def base_score(candidate: Candidate, source: Source) -> int:
    """Điểm tất định lúc gom (lưu DB): % giảm, từ "hot", nguồn chính chủ."""
    low = fold(candidate.title)
    score = 10
    pct = discount_pct(candidate.title)
    if pct:
        score += min(pct, 90) // 2
    score += 15 * sum(1 for word in HOT_WORDS if word in low)
    if any(word in low for word in _BANK_WORDS):
        score -= 8
    if source.all_promos:
        score += 5
    return max(0, score)


def product_score(pct: int, saving: int) -> int:
    """Điểm sản phẩm đang giảm: % giảm là chính, tiền giảm tuyệt đối cộng thêm (tối đa 20:
    giảm 2 triệu trở lên)."""
    return max(0, min(pct, 99)) * 2 + min(max(saving, 0) // 100_000, 20)


def is_product(row: dict) -> bool:
    return str(row.get("kind") or "promo") == "product"


def final_score(row: dict, now: dt.datetime) -> int:
    """Điểm lúc hiển thị: điểm gom + mới thấy trong 24 giờ."""
    score = int(row.get("score") or 0)
    first_seen = row.get("first_seen")
    if isinstance(first_seen, dt.datetime):
        age = now - first_seen.astimezone(now.tzinfo)
        if age <= dt.timedelta(hours=_RECENT_BONUS_HOURS):
            score += 10
    return score


def matches(row: dict, keyword: str) -> bool:
    """Từ khoá người dùng (đã bỏ dấu) nằm trong tiêu đề/tóm tắt/tên nguồn hoặc đường dẫn
    link ("tủ lạnh" khớp /tu-lanh/samsung-inverter-382-lit dù tên không có chữ tủ lạnh)."""
    needle = " ".join(fold(keyword).split())
    if not needle:
        return True
    path = str(row.get("url") or "").split("//", 1)[-1].split("?", 1)[0].replace("-", " ")
    hay = fold(f"{row.get('title', '')} {row.get('summary', '')} {row.get('source', '')} {path}")
    return needle in hay


def pick_top(rows: list[dict], now: dt.datetime, limit: int, *, per_source: int = MAX_PER_SOURCE):
    """Top ``limit`` deal theo điểm, mỗi nguồn tối đa ``per_source`` (bản tin không bị 1
    chuỗi chiếm hết); thứ tự trả về theo nhóm rồi theo điểm."""
    ranked = sorted(rows, key=lambda r: (-final_score(r, now), str(r.get("first_seen") or "")))
    counts: dict[str, int] = {}
    chosen: list[dict] = []
    for row in ranked:
        source = str(row.get("source") or "")
        if counts.get(source, 0) >= per_source:
            continue
        counts[source] = counts.get(source, 0) + 1
        chosen.append(row)
        if len(chosen) >= limit:
            break
    return chosen
