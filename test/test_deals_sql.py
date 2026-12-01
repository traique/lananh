"""SQL kho khuyến mãi (migrations/034, core/repositories/deals.py) trên PostgreSQL thật:
upsert giữ first_seen, đếm dòng mới, lọc theo thời gian, dọn theo retention.

Opt-in như test_delivery_sql.py: TEST_PGLITE=1 hoặc TEST_DATABASE_URL (DB dùng một lần).
"""

import datetime as dt

import pytest

import test_delivery_sql as _delivery_sql
from core import database as db
from services import db_maintenance

sql_pool = _delivery_sql.sql_pool
delivery_db = _delivery_sql.delivery_db
T0 = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.timezone.utc)


def _ts(value) -> dt.datetime:
    """PGlite trả timestamptz dạng chuỗi ISO ("...Z"); asyncpg trả datetime."""
    if isinstance(value, dt.datetime):
        return value.astimezone(dt.timezone.utc)
    return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(dt.timezone.utc)


def _row(key: str, title: str, score: int = 10) -> dict:
    return {
        "source": "vincom",
        "group_key": "tttm",
        "url_key": f"https://vincom.com.vn/promotion/{key}",
        "url": f"https://vincom.com.vn/promotion/{key}",
        "title": title,
        "summary": "",
        "discount_pct": 50 if "50%" in title else None,
        "score": score,
        "published_at": None,
    }


@pytest.mark.asyncio
async def test_upsert_giu_first_seen_va_loc_theo_thoi_gian(delivery_db):
    assert await db.deals_upsert([_row("a", "Nitori giảm 50%"), _row("b", "IVY sale")], T0) == [
        "https://vincom.com.vn/promotion/a",
        "https://vincom.com.vn/promotion/b",
    ]
    later = T0 + dt.timedelta(hours=6)
    # Gom lại: a còn trên trang (đổi điểm), b không còn, c mới.
    assert await db.deals_upsert(
        [_row("a", "Nitori giảm 50% (mới)", 70), _row("c", "Mới")], later
    ) == ["https://vincom.com.vn/promotion/c"]
    rows = {r["url_key"]: r for r in await db.deals_list_recent(limit=10)}
    assert _ts(rows["https://vincom.com.vn/promotion/a"]["first_seen"]) == T0
    assert _ts(rows["https://vincom.com.vn/promotion/a"]["last_seen"]) == later
    assert rows["https://vincom.com.vn/promotion/a"]["title"] == "Nitori giảm 50% (mới)"
    assert rows["https://vincom.com.vn/promotion/a"]["score"] == 70
    assert _ts(rows["https://vincom.com.vn/promotion/b"]["last_seen"]) == T0
    new = await db.deals_list_recent(first_seen_after=T0 + dt.timedelta(hours=1))
    assert [r["url_key"].rsplit("/", 1)[1] for r in new] == ["c"]
    still = await db.deals_list_recent(last_seen_after=T0 + dt.timedelta(hours=1))
    assert sorted(r["url_key"].rsplit("/", 1)[1] for r in still) == ["a", "c"]
    assert await db.deals_count_all() == 3
    assert _ts(await db.deals_latest_seen()) == later


@pytest.mark.asyncio
async def test_san_pham_kem_gia(delivery_db):
    row = {
        **_row("sp", "Samsung Galaxy A27 5G"),
        "kind": "product",
        "price": 5_990_000,
        "old_price": 8_490_000,
        "discount_pct": 29,
    }
    assert await db.deals_upsert([row], T0) == ["https://vincom.com.vn/promotion/sp"]
    got = (await db.deals_list_recent())[0]
    assert (got["kind"], int(got["price"]), int(got["old_price"]), got["discount_pct"]) == (
        "product",
        5_990_000,
        8_490_000,
        29,
    )
    await db.deals_upsert([{**row, "price": None}], T0 + dt.timedelta(hours=1))
    assert int((await db.deals_list_recent())[0]["price"]) == 5_990_000  # giữ giá cũ khi thiếu


@pytest.mark.asyncio
async def test_retention_xoa_deal_khong_con_thay(delivery_db):
    old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=40)
    await db.deals_upsert([_row("old", "Deal cũ")], old)
    await db.deals_upsert([_row("new", "Deal mới")])
    rule = next(r for r in db_maintenance.RETENTION_RULES if r.label == "deals")
    await delivery_db.execute(rule.sql, dt.timedelta(days=30), 1000)
    assert [r["title"] for r in await db.deals_list_recent()] == ["Deal mới"]
