"""channels/telegram_groups.py: /nhomtl, /themnhomtl, /xoanhomtl, /dangnoitl, /tongkettl
(Telegram giả, DB giả trong bộ nhớ) và cổng chỉ-chủ-bot của Zalo/Zoom."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import asyncpg
import pytest

from channels import telegram_group_repository as repo
from channels import telegram_groups as tg
from channels import telegram_user as tu
from core import config

CHATS = [
    tu.TgChat(-1003, "Room Chứng Khoán VIP", False, 250, ""),
    tu.TgChat(-1001, "Bản tin vĩ mô", True, None, "vimo_vn"),
    tu.TgChat(-5, "Gia đình", False, 6, ""),
]


@pytest.fixture
def env(monkeypatch):
    state = {"groups": {}, "settings": {}, "fetch": [], "chats": list(CHATS), "partial": False}

    async def list_groups():
        return sorted(state["groups"].values(), key=lambda g: g.alias)

    async def resolve_group(target):
        target = target.strip().lower()
        for group in state["groups"].values():
            if group.alias == target or str(group.chat_id) == target:
                return group
        return None

    async def add_group(chat_id, alias, title, username, is_channel):
        if any(g.alias == alias and g.chat_id != chat_id for g in state["groups"].values()):
            raise asyncpg.UniqueViolationError("trùng tên")
        state["groups"][chat_id] = repo.TgGroup(chat_id, alias, title, username, is_channel)

    async def remove_group(target):
        group = await resolve_group(target)
        if group is not None:
            del state["groups"][group.chat_id]
        return group

    for name, fn in {
        "list_groups": list_groups,
        "resolve_group": resolve_group,
        "add_group": add_group,
        "remove_group": remove_group,
    }.items():
        monkeypatch.setattr(repo, name, fn)

    async def get_setting(key):
        return state["settings"].get(key)

    async def set_setting(key, value):
        state["settings"][key] = value

    monkeypatch.setattr(tg.db, "get_setting", get_setting)
    monkeypatch.setattr(tg.db, "set_setting", set_setting)

    async def list_chats():
        if isinstance(state["chats"], Exception):
            raise state["chats"]
        return list(state["chats"]), state["partial"]

    async def resolve_public(username):
        return tu.TgChat(-1777, "Kênh công khai", True, None, username)

    async def fetch_messages(chat_id, username, start, end, limit=tu.MAX_MESSAGES):
        state["fetch"].append((chat_id, username, start, end))
        return state.get("rows", []), state.get("truncated", False)

    monkeypatch.setattr(tu, "list_chats", list_chats)
    monkeypatch.setattr(tu, "resolve_public", resolve_public)
    monkeypatch.setattr(tu, "fetch_messages", fetch_messages)
    return state


async def _say(text):
    result = await tg.maybe_handle(text)
    assert result is not None
    return "\n".join(result.messages)


@pytest.mark.asyncio
async def test_nhomtl_danh_so_theo_ten_va_loc_giu_so_goc(env):
    text = await _say("/nhomtl")
    assert "1. 📢 Bản tin vĩ mô · @vimo_vn" in text
    assert "2. 👥 Gia đình · 6 người" in text
    assert "3. 👥 Room Chứng Khoán VIP · 250 người" in text
    filtered = await _say("/nhomtl chung khoan")
    assert "3. 👥 Room Chứng Khoán VIP" in filtered and "Gia đình" not in filtered
    assert "(1/3)" in filtered
    assert await _say("/nhomtl không có") == (
        "Không có nhóm/kênh nào tên chứa “không có”. Gõ /nhomtl để xem tất cả."
    )


@pytest.mark.asyncio
async def test_themnhomtl_theo_so_dat_ten_theo_ten_nhom_va_danh_dau_trong_danh_sach(env):
    assert "Gõ /nhomtl" in await _say("/themnhomtl 3")  # chưa xem danh sách
    await _say("/nhomtl")
    reply = await _say("/themnhomtl 3")
    assert "✅ Đã theo dõi nhóm Room Chứng Khoán VIP với tên “room-chung-khoan-vip”" in reply
    assert "/dangnoitl room-chung-khoan-vip" in reply
    assert env["groups"][-1003].alias == "room-chung-khoan-vip"
    assert "đã được theo dõi với tên “room-chung-khoan-vip”" in await _say("/themnhomtl 3")
    # Kèm tên thì đổi tên gợi nhớ.
    assert "với tên “vip”" in await _say("/themnhomtl 3 VIP")
    assert "3. 👥 Room Chứng Khoán VIP · 250 người ✅ vip" in await _say("/nhomtl")
    assert "trùng" not in await _say("/themnhomtl 1 vimo")
    assert "đang dùng cho nhóm/kênh khác" in await _say("/themnhomtl 2 vip")
    assert "chỉ có 3 nhóm/kênh" in await _say("/themnhomtl 9")


@pytest.mark.asyncio
async def test_themnhomtl_kenh_cong_khai_va_theo_id(env):
    reply = await _say("/themnhomtl @kenhcongkhai tin-nhanh")
    assert "✅ Đã theo dõi kênh Kênh công khai với tên “tin-nhanh”" in reply
    assert env["groups"][-1777].username == "kenhcongkhai"
    # Kênh chưa tham gia không có trong danh sách hội thoại: vẫn liệt kê là đang theo dõi.
    assert "Đang theo dõi thêm (kênh công khai chưa tham gia...): tin-nhanh" in await _say(
        "/nhomtl"
    )
    assert "với tên “nha”" in await _say("/themnhomtl -5 nha")
    assert "không ở nhóm/kênh nào có ID -999999" in await _say("/themnhomtl -999999")
    assert "Chọn nhóm/kênh theo số" in await _say("/themnhomtl abc")
    assert "Cú pháp" in await _say("/themnhomtl")


@pytest.mark.asyncio
async def test_xoanhomtl(env):
    await _say("/themnhomtl -5 nha")
    assert await _say("/xoanhomtl NHA") == "✅ Đã ngừng theo dõi nhóm nha."
    assert "Không có “nha”" in await _say("/xoanhomtl nha")
    assert "Chưa theo dõi nhóm/kênh Telegram nào" in await _say("/xoanhomtl")


@pytest.mark.asyncio
async def test_dangnoitl_doc_tin_hom_nay_nguyen_van(env):
    await _say("/themnhomtl @vimo_vn vimo")
    sent = datetime.now(timezone.utc) - timedelta(minutes=5)
    env["rows"] = [
        tu.TgMessage("7", "Admin", "VNINDEX giữ 1.250", sent),
        tu.TgMessage("8", "Lan", "đồng ý", sent, "VNINDEX giữ 1.250"),
    ]
    env["truncated"] = True
    text = await _say("/dangnoitl vimo")
    assert "💬 THẢO LUẬN HÔM NAY — VIMO" in text and "2 tin nhắn" in text
    assert "⚠️ Nhiều tin quá, chỉ đọc 2000 tin gần nhất." in text
    assert "Admin: VNINDEX giữ 1.250" in text and '(↪ trả lời: "VNINDEX giữ 1.250")' in text
    chat_id, username, start, _ = env["fetch"][-1]
    assert (chat_id, username, start.hour, start.minute) == (-1777, "vimo_vn", 0, 0)
    env["rows"], env["truncated"] = [], False
    assert await _say("/dangnoitl vimo") == "📭 Nhóm vimo chưa có tin nhắn nào hôm nay."
    assert "Đang theo dõi: vimo" in await _say("/dangnoitl khac")
    assert "Cú pháp: /dangnoitl" in await _say("/dangnoitl")


@pytest.mark.asyncio
async def test_tongkettl_dung_chung_khung_tong_ket_va_rao_nguon_telegram(env, monkeypatch):
    calls = []

    async def summarize(alias, rows, start, end, *, source, note=""):
        calls.append((alias, len(rows), end - start, source, note))
        return "TỔNG KẾT"

    monkeypatch.setattr(tg, "summarize_rows", summarize)
    await _say("/themnhomtl -5 gia dinh")
    env["rows"] = [tu.TgMessage("1", "A", "x", datetime.now(timezone.utc))]
    assert await _say("/tongkettl gia dinh 7d") == "TỔNG KẾT"
    assert calls[-1] == ("gia dinh", 1, timedelta(days=7), "tin nhắn nhóm Telegram", "")
    assert await _say("/tongkettl gia dinh") == "TỔNG KẾT"
    assert calls[-1][2] == timedelta(hours=24)


@pytest.mark.asyncio
async def test_loi_telegram_van_hien_nhom_dang_theo_doi(env):
    await _say("/themnhomtl -5 nha")
    env["chats"] = tu.TelegramUserError(tu.NOT_CONFIGURED)
    text = await _say("/nhomtl")
    assert text.startswith("Chưa bật đọc nhóm Telegram") and "Đang theo dõi: nha" in text
    # Lỗi ở lệnh khác cũng thành câu trả lời, không văng lỗi ra kênh.
    assert "Chưa bật đọc nhóm Telegram" in await _say("/themnhomtl -1003")


@pytest.mark.asyncio
async def test_zalo_zoom_chi_chu_bot(env, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_USER_ID", 42)
    assert await tg.maybe_handle_for(42, "xin chào") is None
    assert await tg.maybe_handle_for(-7, "/nhomtl") is None  # thành viên Zalo
    result = await tg.maybe_handle_for(42, "/NHOMTL@lananh_bot")
    assert result is not None and "Bản tin vĩ mô" in result.messages[0]
    assert tg.command_of("  /DangNoiTL@bot vimo") == "/dangnoitl"


@pytest.mark.asyncio
async def test_dispatch_zalo_zoom_chu_bot_va_controller_zalo_duoc_nguoi_khac_vao_bang_lenh(
    env, monkeypatch
):
    from services import channel_dispatch, reply_audience, usage_quota
    from services.channel_result import ChannelResult

    monkeypatch.setattr(config, "ALLOWED_USER_ID", 42)

    async def allow(*args, **kwargs):
        return usage_quota.ALLOW

    monkeypatch.setattr(usage_quota, "check", allow)
    chats = []

    async def chat(user_id, text, is_admin):
        chats.append((user_id, text))
        return ChannelResult(["bảng lệnh"])

    async def no_cache(*args):
        return None

    async def run(user_id, event_id):
        payload = await channel_dispatch.dispatch(
            channel_dispatch.DispatchRequest(
                account_id="acc",
                event_id=event_id,
                cache_kind="text",
                user_id=user_id,
                is_admin=True,
                channel="zalo",
                text="/nhomtl",
                turn_key=f"zalo:{user_id}",
            ),
            channel_dispatch.DispatchHandlers(
                chat=chat,
                get_cached=no_cache,
                save_cached=no_cache,
                telegram=tg.maybe_handle_for,
            ),
        )
        return payload["messages"][0]

    assert "Bản tin vĩ mô" in await run(42, "zoom-1")  # Zoom: chủ bot
    controller = reply_audience.ReplyAudience(owner_check=lambda: _true())
    with reply_audience.use(controller):  # Zalo: tài khoản controller của chủ bot
        assert "Bản tin vĩ mô" in await run(-3, "zalo-1")
    assert chats == []
    # Admin Zalo khác: rơi xuống bảng lệnh (trả "Lệnh này chỉ dành cho chủ bot.").
    assert await run(-7, "zalo-2") == "bảng lệnh" and chats == [(-7, "/nhomtl")]


async def _true():
    return True
