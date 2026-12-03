"""Gom tin trùng giữa các nguồn: cùng 1 chuyện, khác link (VnExpress, Tuổi Trẻ, CafeF cùng
đưa tin giá vàng; 1 bài báo vừa ở Hugging Face vừa ở arXiv, alphaXiv).

Ý lấy từ last30days-skill (github.com/mvanhorn/last30days-skill, MIT License), diễn đạt lại
và tối giản (không thêm thư viện, không gọi AI): gộp các bản của cùng 1 tin rồi coi "nhiều
nguồn cùng đưa" là tín hiệu tin đáng chú ý.

Cách so: tiêu đề bỏ dấu, chữ thường, bỏ từ chung chung (giá, hôm nay, tăng...) và số ngắn
(ngày tháng, năm) thành 1 tập từ; 2 tiêu đề là cùng chuyện khi chung ít nhất ``MIN_SHARED``
từ VÀ Jaccard >= ``MIN_JACCARD``. Ngưỡng cố ý cao: gộp nhầm làm mất 1 tin khác, còn bỏ sót
thì chỉ như trước (2 bài cùng chuyện). Tiêu đề quá ngắn (dưới 3 từ có nghĩa) không bao giờ
bị gộp theo chữ. ``key`` (vd mã arXiv) khớp thì gộp luôn, không cần so chữ.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import TypeVar

from core.text_normalize import fold

T = TypeVar("T")

MIN_SHARED = 3
MIN_JACCARD = 0.6

_TOKEN_RE = re.compile(r"[^\W_]+")
# Đã bỏ dấu (core.text_normalize.fold): "mới"/"mỗi" cùng thành "moi", "năm"/"nam" thành "nam".
_STOPWORDS = frozenset(
    {
        # tiếng Việt: hư từ, thời gian, động từ thị trường chung chung, địa danh rất hay gặp
        "va", "la", "co", "cua", "cho", "voi", "trong", "tai", "tu", "den", "duoc", "bi",
        "se", "da", "dang", "nhung", "cac", "mot", "nhieu", "sau", "truoc", "khi", "ve",
        "theo", "hom", "nay", "moi", "ngay", "nam", "thang", "tuan", "gio", "nguoi", "do",
        "thi", "ma", "nhu", "hon", "vi", "de", "tren", "duoi", "vao", "len", "xuong",
        "con", "chi", "cung", "van", "khong", "chua", "het", "rat", "qua", "lai", "gi",
        "nao", "sao", "the", "nhat", "gia", "tang", "giam", "tin", "viet", "ha", "noi",
        "tp", "hcm",
        # tiếng Anh (bài báo, Hacker News)
        "a", "an", "and", "are", "as", "at", "by", "for", "from", "how", "in", "is", "it",
        "new", "of", "on", "or", "to", "via", "what", "why", "with", "your",
    }
)  # fmt: skip


def title_tokens(title: str) -> frozenset[str]:
    """Tập từ có nghĩa của 1 tiêu đề (đã bỏ dấu, chữ thường)."""
    out: set[str] = set()
    for token in _TOKEN_RE.findall(fold(title)):
        if token in _STOPWORDS:
            continue
        if token.isdigit():
            # Ngày tháng (3/12), số nhỏ, năm (2026) có ở mọi tiêu đề cùng ngày; "160" (triệu
            # đồng), "5090" (tên chip) thì giữ.
            if len(token) < 3 or (len(token) == 4 and token[:2] in {"19", "20"}):
                continue
        elif len(token) < 2:
            continue
        out.add(token)
    return frozenset(out)


def same_story(a: frozenset[str], b: frozenset[str]) -> bool:
    """2 tập từ tiêu đề (``title_tokens``) có phải cùng 1 chuyện không."""
    shared = len(a & b)
    return shared >= MIN_SHARED and shared >= MIN_JACCARD * len(a | b)


def group(
    items: Iterable[T],
    title: Callable[[T], str],
    key: Callable[[T], str] | None = None,
) -> list[list[T]]:
    """Chia ``items`` thành nhóm cùng chuyện, giữ thứ tự xuất hiện. Phần tử đầu mỗi nhóm là
    bản đại diện (caller xếp nguồn ưu tiên lên trước); bản sau chỉ so với bản đại diện,
    không nối chuỗi A~B~C."""
    groups: list[tuple[str, frozenset[str], list[T]]] = []
    for item in items:
        item_key = key(item) if key else ""
        tokens = title_tokens(title(item))
        for group_key, group_tokens, members in groups:
            if (item_key and item_key == group_key) or same_story(tokens, group_tokens):
                members.append(item)
                break
        else:
            groups.append((item_key, tokens, [item]))
    return [members for _, _, members in groups]
