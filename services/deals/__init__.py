"""Khuyến mãi, voucher điện máy và trung tâm thương mại - gom bằng code từ trang chính
thức của các chuỗi (services/deals/sources.py), không AI.

- ``collect``: tải + bóc + chấm điểm + ghi bảng ``deals`` (migrations/034).
- ``delivery``: bản tin khuyến mãi hằng ngày (/khuyenmai on), vòng nền gom + gửi.
- ``commands``: lệnh /khuyenmai cho 3 kênh.
- ``parsers`` / ``rank`` / ``format``: thuần code, test offline với mẫu test/data/deals/.

Tài liệu: docs/tro-ly.md mục "Khuyến mãi", kế hoạch docs/ke-hoach-khuyen-mai.md.
"""

from __future__ import annotations

from services.deals.collect import run as collect_now
from services.deals.commands import handle
from services.deals.delivery import (
    build_notice,
    get_settings,
    run_due,
    set_enabled,
    set_notify_callback,
    start,
    stop,
)
from services.deals.sources import SOURCES, enabled_sources

__all__ = [
    "SOURCES",
    "build_notice",
    "collect_now",
    "enabled_sources",
    "get_settings",
    "handle",
    "run_due",
    "set_enabled",
    "set_notify_callback",
    "start",
    "stop",
]
