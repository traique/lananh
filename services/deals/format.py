"""Dựng tin khuyến mãi (chữ thuần, mọi kênh): tiêu đề + nguồn + link, gom theo nhóm.
Zalo không dựng markdown nên không dùng đậm/link markdown; Telegram đã tắt link
preview cho mọi tin bot gửi."""

from __future__ import annotations

import datetime as dt

from services.deals import sources as src
from services.deals.rank import discount_pct

MAX_CHARS = 3500
_TITLE_CHARS = 120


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
    """Tin gom theo nhóm (điện máy trước, TTTM sau), giữ thứ tự ``rows`` trong nhóm;
    cắt khi vượt ``max_chars`` (ghi số deal còn lại)."""
    header = header if header is not None else f"🛍️ KHUYẾN MÃI HOT {now:%d/%m}"
    lines = [header]
    index = 0
    used = len(header)
    cut = 0
    for group, label in src.GROUP_LABELS.items():
        group_rows = [r for r in rows if r.get("group_key") == group]
        if not group_rows:
            continue
        title = f"\n{src.GROUP_ICONS.get(group, '')} {label}"
        block: list[str] = [title]
        block_len = len(title) + 1
        for row in group_rows:
            line = _line(index + 1, row)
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
