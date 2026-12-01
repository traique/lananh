"""SQL kho khuyến mãi (migrations/034, services/deals).

Hàm nhận ``pool`` như các repository khác; wrapper có retry kết nối ở core/database.py.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from typing import Any

# Cột trả về cho services/deals (dict).
_COLUMNS = (
    "id, source, group_key, url_key, url, title, summary, discount_pct, score, "
    "published_at, first_seen, last_seen, kind, price, old_price"
)


async def upsert(pool: Any, rows: Iterable[dict], now: dt.datetime | None = None) -> list[str]:
    """Ghi các deal vừa gom: link mới thì INSERT (first_seen = now), link đã có thì cập
    nhật tiêu đề/điểm/last_seen và GIỮ first_seen. Trả url_key các dòng MỚI (theo thứ tự
    ghi) - services/deals/watch.py báo người theo dõi từ khoá."""
    rows = list(rows)
    if not rows:
        return []
    stamp = now or dt.datetime.now(dt.timezone.utc)
    inserted: list[str] = []
    async with pool.acquire() as conn:
        async with conn.transaction():
            for row in rows:
                is_new = await conn.fetchval(
                    """
                    INSERT INTO deals (source, group_key, url_key, url, title, summary,
                                       discount_pct, score, published_at, first_seen, last_seen,
                                       kind, price, old_price)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $10, $11, $12, $13)
                    ON CONFLICT (url_key) DO UPDATE SET
                        title = EXCLUDED.title,
                        summary = CASE WHEN EXCLUDED.summary <> '' THEN EXCLUDED.summary
                                       ELSE deals.summary END,
                        discount_pct = COALESCE(EXCLUDED.discount_pct, deals.discount_pct),
                        score = EXCLUDED.score,
                        published_at = COALESCE(EXCLUDED.published_at, deals.published_at),
                        last_seen = EXCLUDED.last_seen,
                        kind = EXCLUDED.kind,
                        price = COALESCE(EXCLUDED.price, deals.price),
                        old_price = COALESCE(EXCLUDED.old_price, deals.old_price)
                    RETURNING (xmax = 0) AS inserted
                    """,
                    row["source"],
                    row["group_key"],
                    row["url_key"],
                    row["url"],
                    row["title"],
                    row.get("summary") or "",
                    row.get("discount_pct"),
                    int(row.get("score") or 0),
                    row.get("published_at"),
                    stamp,
                    row.get("kind") or "promo",
                    row.get("price"),
                    row.get("old_price"),
                )
                if is_new:
                    inserted.append(row["url_key"])
    return inserted


async def list_recent(
    pool: Any,
    *,
    first_seen_after: dt.datetime | None = None,
    last_seen_after: dt.datetime | None = None,
    limit: int = 300,
) -> list[dict]:
    """Deal theo thời gian: ``first_seen_after`` cho bản tin "deal mới", ``last_seen_after``
    cho lệnh tra (deal còn nằm trên trang nguồn). Lọc theo nguồn/từ khoá làm ở
    services/deals (tập trả về có trần ``limit``)."""
    rows = await pool.fetch(
        f"""
        SELECT {_COLUMNS} FROM deals
        WHERE ($1::timestamptz IS NULL OR first_seen >= $1)
          AND ($2::timestamptz IS NULL OR last_seen >= $2)
        ORDER BY score DESC, first_seen DESC, id DESC
        LIMIT $3
        """,
        first_seen_after,
        last_seen_after,
        limit,
    )
    return [dict(row) for row in rows]


async def count_all(pool: Any) -> int:
    return int(await pool.fetchval("SELECT count(*) FROM deals") or 0)


async def latest_seen(pool: Any) -> dt.datetime | None:
    return await pool.fetchval("SELECT max(last_seen) FROM deals")
