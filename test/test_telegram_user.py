"""channels/telegram_user.py: đổi đối tượng Telethon thành dữ liệu nhỏ, gom tin theo khoảng
giờ, kết nối lười + báo lỗi dễ hiểu (client giả, không mạng)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from telethon import errors

from channels import telegram_user as tu
from core import config

T0 = datetime(2026, 12, 3, 1, 0, tzinfo=timezone.utc)


def _msg(msg_id, minute, text="", **kw):
    return SimpleNamespace(
        id=msg_id,
        date=T0 + timedelta(minutes=minute),
        message=text,
        action=kw.pop("action", None),
        sender=kw.pop("sender", SimpleNamespace(first_name="An", last_name="Lê")),
        sender_id=kw.pop("sender_id", 7),
        post=kw.pop("post", False),
        post_author=kw.pop("post_author", None),
        reply_to=kw.pop("reply_to", None),
    )


async def _aiter(items):
    for item in items:
        yield item


def test_ten_cong_khai():
    assert tu.parse_username("@ChungKhoanVN") == "ChungKhoanVN"
    assert tu.parse_username("https://t.me/chungkhoan_vn/") == "chungkhoan_vn"
    assert tu.parse_username("telegram.me/abcd") == "abcd"
    assert tu.parse_username("12") is None
    assert tu.parse_username("@abc") is None  # dưới 4 ký tự
    assert tu.parse_username("t.me/+AbCdEf") is None  # link mời nhóm riêng tư


def test_nhom_kenh_va_bo_nguoi_dung():
    class ChannelForbidden:
        title = "Bị mời ra"

    channel = SimpleNamespace(
        title=" Kênh VIP ", broadcast=True, username="vip", participants_count=None
    )
    group = SimpleNamespace(title="Room", broadcast=False, megagroup=True, participants_count=120)
    assert tu.chat_from_entity(channel, -1001) == tu.TgChat(-1001, "Kênh VIP", True, None, "vip")
    assert tu.chat_from_entity(group, -1002) == tu.TgChat(-1002, "Room", False, 120, "")
    assert tu.chat_from_entity(SimpleNamespace(first_name="An"), 5) is None
    assert tu.chat_from_entity(SimpleNamespace(title="Hộp thư", monoforum=True), -1003) is None
    assert tu.chat_from_entity(ChannelForbidden(), -1004) is None


@pytest.mark.asyncio
async def test_gom_tin_theo_khoang_cu_truoc_moi_sau_kem_tin_duoc_tra_loi():
    start = T0 + timedelta(minutes=10)
    newest_first = [
        _msg(6, 40, "chốt lời nhé", reply_to=SimpleNamespace(reply_to_msg_id=3)),
        _msg(5, 35, "", action=None),  # ảnh không chú thích
        _msg(
            4,
            30,
            "bài kênh",
            post=True,
            post_author="Admin Hùng",
            sender=SimpleNamespace(title="Kênh VIP"),
        ),
        _msg(
            9, 25, "tin trong chủ đề", reply_to=SimpleNamespace(forum_topic=True, reply_to_msg_id=1)
        ),
        _msg(3, 20, "HPG vùng 25 mua được"),
        _msg(2, 15, "x", action=SimpleNamespace()),  # tin hệ thống
        _msg(1, 5, "trước khoảng"),
    ]
    rows, truncated = await tu.collect_messages(_aiter(newest_first), start, limit=10, scan_cap=20)
    assert not truncated
    assert [(r.sender_name, r.content, r.quote_text) for r in rows] == [
        ("An Lê", "HPG vùng 25 mua được", ""),
        ("An Lê", "tin trong chủ đề", ""),
        ("Admin Hùng", "bài kênh", ""),
        ("An Lê", "chốt lời nhé", "HPG vùng 25 mua được"),
    ]
    assert rows[0].sent_at == T0 + timedelta(minutes=20) and rows[0].sender_id == "7"


@pytest.mark.asyncio
async def test_cham_tran_thi_bao_con_tin_cu_hon():
    start = T0
    many = [_msg(i, 100 - i, f"tin {i}") for i in range(1, 8)]
    rows, truncated = await tu.collect_messages(_aiter(many), start, limit=3, scan_cap=50)
    assert truncated and [r.content for r in rows] == ["tin 3", "tin 2", "tin 1"]
    # Quét hết trần mà chưa về tới đầu khoảng cũng là thiếu tin.
    rows, truncated = await tu.collect_messages(_aiter(many[:4]), start, limit=10, scan_cap=4)
    assert truncated and len(rows) == 4
    rows, truncated = await tu.collect_messages(_aiter(many[:4]), start, limit=10, scan_cap=50)
    assert not truncated


@pytest.mark.asyncio
async def test_tin_dai_bi_cat_va_trich_dan_san_co_duoc_giu():
    reply = SimpleNamespace(quote_text="đoạn trích", reply_to_msg_id=99)
    rows, _ = await tu.collect_messages(
        _aiter([_msg(1, 1, "a" * 5000, reply_to=reply)]), T0, limit=5, scan_cap=10
    )
    assert len(rows[0].content) == tu._MAX_TEXT and rows[0].quote_text == "đoạn trích"


# ─── Kết nối ─────────────────────────────────────────────────────────────────────


class FakeClient:
    def __init__(self, *, authorized=True, cached=False, error=None):
        self.authorized = authorized
        self.cached = cached
        self.error = error
        self.connected = False
        self.calls: list[str] = []
        self.iter_args = None

    def is_connected(self):
        return self.connected

    async def connect(self):
        self.calls.append("connect")
        self.connected = True

    async def disconnect(self):
        self.calls.append("disconnect")
        self.connected = False

    async def is_user_authorized(self):
        return self.authorized

    async def get_input_entity(self, peer):
        self.calls.append(f"entity:{peer}")
        if self.error:
            raise self.error
        if not self.cached:
            raise ValueError("Could not find the input entity")
        return f"peer:{peer}"

    async def get_dialogs(self, limit=None):
        self.calls.append("dialogs")
        self.cached = True

    def iter_messages(self, peer, limit=None, offset_date=None):
        self.iter_args = (peer, limit, offset_date)
        return _aiter([_msg(2, 30, "tin mới"), _msg(1, -5, "hôm qua")])

    def iter_dialogs(self, limit=None, ignore_migrated=False):
        group = SimpleNamespace(title="Room", broadcast=False, participants_count=3)
        user = SimpleNamespace(first_name="An")
        return _aiter([SimpleNamespace(id=-1001, entity=group), SimpleNamespace(id=5, entity=user)])


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_USER_API_ID", 123)
    monkeypatch.setattr(config, "TELEGRAM_USER_API_HASH", "hash")
    monkeypatch.setattr(config, "TELEGRAM_USER_SESSION", "1Abc")
    monkeypatch.setattr(tu, "_client", None)
    monkeypatch.setattr(tu, "_idle_task", None)
    holder = {"client": FakeClient()}
    monkeypatch.setattr(tu, "_new_client", lambda: holder["client"])
    yield holder
    task = tu._idle_task
    if task is not None:
        task.cancel()


@pytest.mark.asyncio
async def test_chua_cau_hinh_thi_bao_cach_bat(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_USER_SESSION", "")
    assert not tu.configured()
    with pytest.raises(tu.TelegramUserError, match="TELEGRAM_USER_SESSION"):
        await tu.list_chats()


@pytest.mark.asyncio
async def test_doc_tin_nap_danh_sach_hoi_thoai_khi_chua_co_entity_roi_ngat_khi_tat(fake):
    client = fake["client"]
    end = T0 + timedelta(hours=1)
    rows, truncated = await tu.fetch_messages(-1001, "", T0, end, limit=10)
    assert [r.content for r in rows] == ["tin mới"] and not truncated
    assert client.calls[:4] == ["connect", "entity:-1001", "dialogs", "entity:-1001"]
    assert client.iter_args == ("peer:-1001", 20, end)
    assert tu._idle_task is not None  # hẹn ngắt khi rảnh
    await tu.close()
    assert client.calls[-1] == "disconnect" and tu._idle_task is None


@pytest.mark.asyncio
async def test_kenh_cong_khai_doc_lai_bang_ten_sau_khoi_dong(fake):
    client = fake["client"]

    async def by_name(peer):
        client.calls.append(f"entity:{peer}")
        if peer == "vipkenh":
            return "peer:vip"
        raise ValueError

    client.get_input_entity = by_name
    rows, _ = await tu.fetch_messages(-1009, "vipkenh", T0, T0 + timedelta(hours=1))
    assert "dialogs" not in client.calls and client.iter_args[0] == "peer:vip"


@pytest.mark.asyncio
async def test_danh_sach_chi_lay_nhom_kenh(fake):
    chats, partial = await tu.list_chats()
    assert chats == [tu.TgChat(-1001, "Room", False, 3, "")] and not partial


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("client", "message"),
    [
        (FakeClient(authorized=False), "hết hiệu lực"),
        (FakeClient(error=errors.FloodWaitError(request=None, capture=120)), "chờ 120 giây"),
        (FakeClient(error=errors.ChannelPrivateError(request=None)), "không còn đọc được"),
        (FakeClient(error=errors.AuthKeyUnregisteredError(request=None)), "hết hiệu lực"),
        (FakeClient(error=ConnectionError("down")), "Không kết nối được"),
        (FakeClient(error=RuntimeError("lạ")), "bị lỗi"),
    ],
)
async def test_loi_telethon_thanh_cau_de_hieu(fake, client, message):
    fake["client"] = client
    with pytest.raises(tu.TelegramUserError, match=message):
        await tu.fetch_messages(-1001, "", T0, T0 + timedelta(hours=1))
