"""Dựng tin khuyến mãi (chữ thuần, mọi kênh): tiêu đề + nguồn + link, gom theo nhóm.
Zalo không dựng markdown nên không dùng đậm/link markdown; Telegram đã tắt link
preview cho mọi tin bot gửi."""

from __future__ import annotations

import datetime as dt

from services.deals import sources as src
from services.deals.rank import discount_pct, is_product

MAX_CHARS = 3500
_TITLE_CHARS = 120
_PRODUCT_CHARS = 90
PRODUCT_HEADER = "📱 Sản phẩm đang giảm sâu"
PROMO_HEADER = "🎯 Chương trình đang chạy"


def vnd(value) -> str:
    try:
        return f"{int(value):,}".replace(",", ".") + "đ"
    except (TypeError, ValueError):
        return ""


def product_line(index: int, row: dict) -> str:
    """ "1. Galaxy A27 8GB/128GB: 5.990.000đ (-30%, cũ 8.490.000đ) · Thế Giới Di Động" + link."""
    name = str(row.get("title") or "")
    if len(name) > _PRODUCT_CHARS:
        name = name[: _PRODUCT_CHARS - 1].rstrip() + "…"
    pct = row.get("discount_pct")
    old = vnd(row.get("old_price"))
    detail = ", ".join(x for x in (f"-{pct}%" if pct else "", f"cũ {old}" if old else "") if x)
    price = vnd(row.get("price"))
    head = f"{index}. {name}: {price}" + (f" ({detail})" if detail else "")
    return f"{head} · {label(str(row.get('source') or ''))}\n   {row.get('url')}"


def label(source_key: str) -> str:
    source = src.by_key(source_key)
    return source.label if source else source_key


def _line(index: int, row: dict) -> str:
    title = str(row.get("title") or "")
    if len(title) > _TITLE_CHARS:
        title = title[: _TITLE_CHARS - 1].rstrip() + "…"
    pct = row.get("discount_pct") or discount_pct(title)
    tag = f" (-{pct}%)" if pct and f"{pct}%" not in title else ""
    return f"{index}. {label(str(row.get('source') or ''))}: {title}{tag}\n   {row.get('url')}"


def render(
    rows: list[dict],
    now: dt.datetime,
    *,
    header: str | None = None,
    footer: str | None = None,
    max_chars: int = MAX_CHARS,
) -> str:
    """Tin: sản phẩm đang giảm (tên, giá, % giảm, giá cũ) trước, rồi chương trình theo nhóm
    (điện máy, TTTM); giữ thứ tự ``rows`` trong từng khối; cắt khi vượt ``max_chars`` (ghi
    số deal còn lại)."""
    header = header if header is not None else f"🛍️ KHUYẾN MÃI HOT {now:%d/%m}"
    lines = [header]
    index = 0
    used = len(header)
    cut = 0
    products = [r for r in rows if is_product(r)]
    promos = [r for r in rows if not is_product(r)]
    blocks: list[tuple[str, list[dict], bool]] = []
    if products:
        blocks.append((PRODUCT_HEADER, products, True))
    for group, group_label in src.GROUP_LABELS.items():
        group_rows = [r for r in promos if r.get("group_key") == group]
        if group_rows:
            icon = (
                "🎯" if group == src.GROUP_DIEN_MAY and products else src.GROUP_ICONS.get(group, "")
            )
            name = (
                PROMO_HEADER[2:].strip()
                if group == src.GROUP_DIEN_MAY and products
                else group_label
            )
            blocks.append((f"{icon} {name}", group_rows, False))
    for title, group_rows, as_product in blocks:
        title = f"\n{title}"
        block: list[str] = [title]
        block_len = len(title) + 1
        for row in group_rows:
            line = product_line(index + 1, row) if as_product else _line(index + 1, row)
            if used + block_len + len(line) + 1 > max_chars:
                cut += 1
                continue
            index += 1
            block.append(line)
            block_len += len(line) + 1
        if len(block) > 1:
            lines.extend(block)
            used += block_len
    if cut:
        lines.append(f"… và {cut} deal nữa, nhắn /khuyenmai để xem thêm.")
    if footer:
        lines.append("\n" + footer)
    return "\n".join(lines)
