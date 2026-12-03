"""Bảng telegram_groups (migration 036) trên PostgreSQL thật.

Opt-in như test_delivery_sql.py: TEST_PGLITE=1 hoặc TEST_DATABASE_URL (DB dùng một lần).
"""

import pytest

import test_delivery_sql as _delivery_sql
from channels import telegram_group_repository as repo

sql_pool = _delivery_sql.sql_pool
delivery_db = _delivery_sql.delivery_db


@pytest.mark.asyncio
async def test_them_doi_ten_tim_va_bo_theo_doi(delivery_db):
    await repo.add_group(-1001234567890, "VIP", "Room VIP", "", False)
    await repo.add_group(-1009, "vimo", "Bản tin vĩ mô", "vimo_vn", True)
    assert [g.alias for g in await repo.list_groups()] == ["vimo", "vip"]

    by_alias = await repo.resolve_group(" Vip ")
    assert by_alias == repo.TgGroup(-1001234567890, "vip", "Room VIP", "", False)
    assert await repo.resolve_group("-1009") == repo.TgGroup(
        -1009, "vimo", "Bản tin vĩ mô", "vimo_vn", True
    )
    assert await repo.resolve_group("khong-co") is None

    # Cùng chat_id: đổi tên gợi nhớ; tên đã dùng cho nhóm khác: lỗi unique (asyncpg:
    # UniqueViolationError, channels/telegram_groups báo "đang dùng cho nhóm/kênh khác").
    await repo.add_group(-1009, "vi-mo", "Bản tin vĩ mô", "vimo_vn", True)
    assert [g.alias for g in await repo.list_groups()] == ["vi-mo", "vip"]
    with pytest.raises(Exception, match="telegram_groups_alias_key"):
        await repo.add_group(-1009, "vip", "Bản tin vĩ mô", "vimo_vn", True)

    removed = await repo.remove_group("VI-MO")
    assert removed is not None and removed.chat_id == -1009
    assert await repo.remove_group("vi-mo") is None
    assert (await repo.remove_group("-1001234567890")).alias == "vip"
    assert await repo.list_groups() == []
