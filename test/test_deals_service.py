"""services/deals: gom (fetch giả, DB giả), sức khoẻ nguồn, Tavily dự phòng có trần,
bản tin hằng ngày (cấu hình, tới giờ, deal mới, gửi qua hub), lệnh /khuyenmai."""

import asyncio
import datetime as dt
import json
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import _deal_samples as samples
from core import alerts, config
from core import database as db
from services import deals, notify_hub, reply_audience
from services.deals import collect, commands, delivery
from services.deals import sources as src

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = dt.datetime(2026, 12, 1, 9, 5, tzinfo=VN)
OWNER = 42
MEMBER = -5

_BODIES = {
    "https://r.jina.ai/https://www.dienmayxanh.com/khuyen-mai": samples.DMX_MD,
    "https://r.jina.ai/https://www.thegioididong.com/tin-tuc/tin-khuyen-mai/31": samples.TGDD_MD,
    "https://dienmaycholon.com/tin-khuyen-mai": samples.CHOLON_HTML,
    "https://www.nguyenkim.com/blog/khuyen-mai-dich-vu-nguyen-kim": samples.NGUYENKIM_HTML,
    "https://r.jina.ai/https://cellphones.com.vn/sforum/khuyen-mai-soc": samples.SFORUM_MD,
    "https://hoanghamobile.com/tin-tuc/category/khuyen-mai/feed/": samples.HOANGHA_RSS,
    "https://vincom.com.vn/uu-dai": samples.VINCOM_HTML,
    "https://lottemart.com.vn/khuyen-mai-gian-hang/": samples.LOTTE_HTML,
    "https://lottemart.com.vn/category/tin-tuc/uu-dai-tu-lotte-mart/feed/": samples.LOTTE_RSS,
    "https://gigamall.com.vn/vn/khuyen-mai-su-kien/khuyen-mai/": samples.GIGAMALL_HTML,
    "https://r.jina.ai/https://vanhanhmall.com/uu-dai-vhm/": samples.VANHANH_MD,
    "https://r.jina.ai/https://www.thegioididong.com/flashsale": samples.TGDD_FLASH_MD,
    "https://r.jina.ai/https://www.dienmayxanh.com/flashsale": samples.DMX_FLASH_MD,
    "https://r.jina.ai/https://dienmaycholon.com/khuyen-mai": samples.CHOLON_SALE_MD,
}


class FakeDb:
    """Bảng deals + settings trong RAM, cùng hợp đồng với core/repositories/deals.py."""

    def __init__(self):
        self.deals: dict[str, dict] = {}
        self.settings: dict[str, str] = {}
        self.next_id = 1

    async def get_setting(self, key):
        return self.settings.get(key)

    async def set_setting(self, key, value):
        self.settings[key] = value

    async def list_settings_with_prefix(self, prefix, limit=100):
        return sorted((k, v) for k, v in self.settings.items() if k.startswith(prefix))[:limit]

    async def deals_upsert(self, rows, now=None):
        inserted = []
        for row in rows:
            key = row["url_key"]
            if key in self.deals:
                self.deals[key].update(title=row["title"], score=row["score"], last_seen=now or NOW)
            else:
                self.deals[key] = {
                    "id": self.next_id,
                    **row,
                    "first_seen": now or NOW,
                    "last_seen": now or NOW,
                }
                self.next_id += 1
                inserted.append(key)
        return inserted

    async def deals_list_recent(self, *, first_seen_after=None, last_seen_after=None, limit=300):
        rows = [
            r
            for r in self.deals.values()
            if (first_seen_after is None or r["first_seen"] >= first_seen_after)
            and (last_seen_after is None or r["last_seen"] >= last_seen_after)
        ]
        rows.sort(key=lambda r: (-r["score"], r["id"]))
        return rows[:limit]

    async def deals_count_all(self):
        return len(self.deals)


@pytest.fixture
def world(monkeypatch):
    fake = FakeDb()
    for name in (
        "get_setting",
        "set_setting",
        "list_settings_with_prefix",
        "deals_upsert",
        "deals_list_recent",
        "deals_count_all",
    ):
        monkeypatch.setattr(db, name, getattr(fake, name))
    fetched: list[str] = []
    failing: set[str] = set()

    async def fetch_bytes(url, headers=None):
        fetched.append(url)
        if any(bad in url for bad in failing):
            raise collect.SourceError("HTTP 503")
        body = _BODIES.get(url)
        if body is None:
            raise collect.SourceError("HTTP 404")
        return body.encode("utf-8")

    monkeypatch.setattr(collect, "fetch_bytes", fetch_bytes)
    monkeypatch.setattr(config, "ALLOWED_USER_ID", OWNER)
    monkeypatch.setattr(config, "DEALS_MAX_MEMBERS", 2)
    monkeypatch.setattr(config, "ZOOM_ENABLED", False)
    monkeypatch.delenv("DEALS_SOURCES", raising=False)
    sent_alerts: list[str] = []
    monkeypatch.setattr(alerts, "send", lambda text, **kw: sent_alerts.append(text) or True)
    telegram: list[tuple[int, str]] = []

    async def notify(uid, text):
        telegram.append((uid, text))

    delivery.set_notify_callback(notify)
    monkeypatch.setattr(notify_hub, "_started", False)  # hub tắt: gửi thẳng
    monkeypatch.setattr(commands, "_bg_collect", None)
    return SimpleNamespace(
        db=fake, fetched=fetched, failing=failing, alerts=sent_alerts, telegram=telegram
    )


# ─── Gom ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_gom_moi_nguon_ghi_kho_va_moc_gom(world):
    result = await collect.run(NOW)
    assert set(result.counts) == {s.key for s in src.SOURCES}
    assert result.failed == {} and result.via_tavily == []
    assert result.inserted == len(world.db.deals) > 15
    titles = {r["title"] for r in world.db.deals.values()}
    assert "Vay tiền mặt CAKE" not in titles
    assert "KHAI TRƯƠNG NGUYỄN KIM HƯNG YÊN" not in titles
    assert (
        "Chi tiêu thả ga, nhận ngay 100.000 VND tại LOTTE MART cùng Eximbank" not in titles
    )  # 2025
    row = next(r for r in world.db.deals.values() if r["source"] == "vincom")
    assert row["discount_pct"] == 50 and row["group_key"] == "tttm" and row["score"] > 50
    product = next(r for r in world.db.deals.values() if "galaxy-a27" in r["url_key"])
    assert product["kind"] == "product" and product["price"] == 5_990_000
    assert product["old_price"] == 8_490_000 and product["discount_pct"] == 29
    assert world.db.settings[collect.LAST_RUN_KEY] == NOW.isoformat()
    # Gom lại: không thêm dòng mới, first_seen giữ nguyên.
    later = NOW + dt.timedelta(hours=6)
    again = await collect.run(later)
    assert again.inserted == 0 and row["first_seen"] == NOW and row["last_seen"] == later


@pytest.mark.asyncio
async def test_nguon_html_loi_thi_qua_jina_roi_tavily_co_tran(world, monkeypatch):
    world.failing.add("vincom.com.vn")  # cả trực tiếp lẫn Jina đều lỗi
    calls: list[dict] = []

    async def enabled():
        return True

    async def search_results(query, max_results=0, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            results=(
                SimpleNamespace(
                    url="https://vincom.com.vn/promotion/tavily-sale-20",
                    title="Vincom sale cuối năm giảm 20%",
                    content="Từ 1/12 tới 31/12.",
                    published_date="2026-11-30",
                ),
            )
        )

    from ai import tavily_client

    monkeypatch.setattr(tavily_client, "get_enabled", enabled)
    monkeypatch.setattr(tavily_client, "search_results", search_results)
    monkeypatch.setenv("DEALS_TAVILY_MAX_PER_DAY", "1")
    result = await collect.run(NOW)
    assert "vincom" not in result.failed and result.via_tavily == ["vincom"]
    assert calls[0]["include_domains"] == ["vincom.com.vn"] and calls[0]["topic"] == "news"
    assert any("r.jina.ai/https://vincom.com.vn/uu-dai" in u for u in world.fetched)
    row = world.db.deals["https://vincom.com.vn/promotion/tavily-sale-20"]
    assert row["discount_pct"] == 20 and row["published_at"].year == 2026
    # Hết ngân sách ngày: lần sau nguồn lỗi hẳn, Tavily không được gọi nữa.
    second = await collect.run(NOW + dt.timedelta(hours=1))
    assert "vincom" in second.failed and len(calls) == 1


@pytest.mark.asyncio
async def test_nguon_loi_lau_ngay_bao_chu_bot_mot_lan(world, monkeypatch):
    world.failing.add("gigamall.com.vn")
    await collect.run(NOW)
    state = json.loads(world.db.settings[collect.HEALTH_KEY])
    assert state["gigamall"]["since"] == NOW.isoformat() and not state["gigamall"]["alerted"]
    assert world.alerts == []
    await collect.run(NOW + dt.timedelta(days=3, minutes=1))
    assert len(world.alerts) == 1 and "Gigamall" in world.alerts[0]
    await collect.run(NOW + dt.timedelta(days=4))
    assert len(world.alerts) == 1  # không báo lại
    world.failing.clear()
    await collect.run(NOW + dt.timedelta(days=5))
    assert json.loads(world.db.settings[collect.HEALTH_KEY]) == {}


def test_refresh_due():
    assert collect.refresh_due(None, NOW, 6)
    assert not collect.refresh_due(NOW - dt.timedelta(hours=5), NOW, 6)
    assert collect.refresh_due(NOW - dt.timedelta(hours=7), NOW, 6)
    night = NOW.replace(hour=2)
    assert not collect.refresh_due(night - dt.timedelta(hours=9), night, 6)


def test_trang_chan_bot_bi_coi_la_loi(monkeypatch):
    class Resp:
        status_code = 200

        async def aiter_bytes(self):
            yield samples.ANTIBOT_MD.encode()

    class Stream:
        async def __aenter__(self):
            return Resp()

        async def __aexit__(self, *a):
            return False

    from services import http_client

    monkeypatch.setattr(
        http_client, "get_client", lambda: SimpleNamespace(stream=lambda *a, **k: Stream())
    )
    with pytest.raises(collect.SourceError, match="chặn bot"):
        asyncio.run(collect.fetch_bytes("https://aeonmall-vietnam.com/"))


# ─── Bản tin hằng ngày ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_cau_hinh_va_tran_thanh_vien_zalo(world):
    assert await delivery.set_enabled("telegram", 999, True) == (
        "Bản tin khuyến mãi trên kênh này chỉ dành cho chủ bot."
    )
    assert await delivery.set_enabled("telegram", OWNER, True, 8) is None
    assert (await delivery.get_settings("telegram", OWNER)) == delivery.DealSettings(True, 8)
    assert await delivery.set_enabled("zalo", -1, True) is None
    assert await delivery.set_enabled("zalo", -2, True) is None
    with reply_audience.use(reply_audience.ReplyAudience(address_form="chị")):
        error = await delivery.set_enabled("zalo", -3, True)
    assert error is not None and "đủ 2 người" in error and "chị" in error
    assert delivery.parse_settings('{"on": true, "hour": 99}').hour == config.DEALS_DEFAULT_HOUR
    assert delivery.parse_settings("rác") == delivery.DealSettings()
    assert {(t.channel, t.user_id) for t in await delivery.list_targets()} == {
        ("telegram", OWNER),
        ("zalo", -1),
        ("zalo", -2),
    }


@pytest.mark.asyncio
async def test_ban_tin_chi_gui_deal_moi_va_im_lang_khi_khong_co(world):
    await collect.run(NOW - dt.timedelta(hours=20))
    await delivery.set_enabled("telegram", OWNER, True, 9)
    assert await delivery.run_due(NOW) == 1
    uid, text = world.telegram[0]
    assert uid == OWNER and text.startswith("🛍️ Khuyến mãi hot 01/12 anh ơi")
    assert "📱 Sản phẩm đang giảm sâu" in text and "🏬 Trung tâm thương mại" in text
    assert text.count("\n   https://") <= config.DEALS_MAX_ITEMS
    assert text.count("\n   https://") >= 8 and "(-" in text
    assert world.db.settings[f"deals_sent:telegram:{OWNER}"] == NOW.isoformat()
    # Cùng ngày không gửi lại; hôm sau không có deal mới -> im lặng nhưng vẫn đánh dấu.
    assert await delivery.run_due(NOW + dt.timedelta(hours=1)) == 0
    tomorrow = NOW + dt.timedelta(days=1)
    await collect.run(tomorrow - dt.timedelta(hours=2))  # cùng deal, không có gì mới
    assert await delivery.run_due(tomorrow) == 0 and len(world.telegram) == 1
    assert world.db.settings[f"deals_sent:telegram:{OWNER}"] == tomorrow.isoformat()
    # Ngày kia có 1 deal mới -> chỉ gửi deal đó.
    day3 = NOW + dt.timedelta(days=2)
    await db.deals_upsert(
        [
            {
                "source": "dmx",
                "group_key": "dien_may",
                "url_key": "https://dienmayxanh.com/khuyen-mai/moi-1",
                "url": "https://www.dienmayxanh.com/khuyen-mai/moi-1",
                "title": "Máy lạnh giảm 40% hôm nay",
                "summary": "",
                "discount_pct": 40,
                "score": 60,
                "published_at": None,
            }
        ],
        day3 - dt.timedelta(hours=1),
    )
    assert await delivery.run_due(day3) == 1
    assert world.telegram[1][1].count("\n   https://") == 1
    assert "Máy lạnh giảm 40%" in world.telegram[1][1]


@pytest.mark.asyncio
async def test_chua_toi_gio_va_khung_gui_bu(world):
    await collect.run(NOW - dt.timedelta(hours=1))
    await delivery.set_enabled("telegram", OWNER, True, 9)
    assert await delivery.run_due(NOW.replace(hour=8, minute=50)) == 0
    assert await delivery.run_due(NOW.replace(hour=12, minute=30)) == 0  # quá khung 3 giờ
    assert await delivery.run_due(NOW.replace(hour=11, minute=30)) == 1


@pytest.mark.asyncio
async def test_ban_tin_qua_hub_khi_hub_bat(world, monkeypatch):
    await collect.run(NOW - dt.timedelta(hours=1))
    await delivery.set_enabled("telegram", OWNER, True, 9)
    offers: list[tuple] = []

    async def offer(channel, user_id, text, *, source, dedup=None, now=None, level=None):
        offers.append((channel, user_id, source, dedup))
        return True

    monkeypatch.setattr(notify_hub, "offer", offer)
    assert await delivery.run_due(NOW) == 1
    assert offers == [("telegram", OWNER, "deals", f"deals:telegram:{OWNER}:2026-12-01")]
    assert world.telegram == []
    assert notify_hub.SOURCES["deals"].digest and notify_hub.SOURCES["deals"].level == "normal"


@pytest.mark.asyncio
async def test_zalo_danh_dau_truoc_khi_vao_outbox(world, monkeypatch):
    await collect.run(NOW - dt.timedelta(hours=1))
    await delivery.set_enabled("zalo", MEMBER, True, 9)
    from channels import zalo_repository, zalo_users

    user = SimpleNamespace(
        internal_user_id=MEMBER, external_id="zl-5", is_active=True, address_form="chị"
    )

    async def list_users():
        return [user]

    outbox: list[tuple[str, str, str]] = []

    async def enqueue_outbox(account_id, recipient, content):
        outbox.append((account_id, recipient, content))

    async def account():
        return "acc"

    monkeypatch.setattr(zalo_users, "list_users", list_users)
    monkeypatch.setattr(zalo_repository, "enqueue_outbox", enqueue_outbox)
    monkeypatch.setattr(zalo_repository, "resolve_active_account_id", account)
    monkeypatch.setenv("ZALO_ENABLED", "1")
    monkeypatch.setenv("ZALO_BRIDGE_SECRET", "s")
    assert await delivery.run_due(NOW) == 1
    assert outbox[0][:2] == ("acc", "zl-5") and "chị ơi" in outbox[0][2]
    assert world.db.settings[f"deals_sent:zalo:{MEMBER}"] == NOW.isoformat()


# ─── Lệnh /khuyenmai ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_lenh_khuyenmai_tra_cuu_loc_va_cai_dat(world):
    empty = await deals.handle("", OWNER, "telegram", True)
    assert "đang trống" in empty and commands._bg_collect is not None
    await commands._bg_collect
    top = await deals.handle("", OWNER, "telegram", True)
    assert top.startswith("🛍️ KHUYẾN MÃI HOT ") and "Vincom:" in top
    assert "📱 Sản phẩm đang giảm sâu" in top and "🎯 Chương trình đang chạy" in top
    assert (
        "Nồi cơm điện tử Sunhouse 1.8 lít SHD8911: 790.000đ (-63%, cũ 2.170.000đ) · Điện máy Xanh"
        in top
    )
    assert top.index("Sunhouse") < top.index("Vincom:")
    vincom = await deals.handle("vincom", OWNER, "telegram", True)
    assert "Vincom - khuyến mãi đang có" in vincom and "Điện máy Xanh" not in vincom
    samsung = await deals.handle("samsung", OWNER, "telegram", True)
    assert "Samsung Galaxy A27 5G 8GB/128GB: 5.990.000đ (-29%" in samsung
    assert "Samsung Inverter 382 lít" in samsung
    # Nơi bán đứng cuối, viết liền hoặc có từ nối: chỉ deal của nơi đó, tiêu đề đúng chữ gõ.
    samsung_dmx = await deals.handle("samsung dienmayxanh", OWNER, "telegram", True)
    assert 'Khuyến mãi có "samsung" ở Điện máy Xanh' in samsung_dmx
    assert "Samsung Inverter 382 lít" in samsung_dmx and "Galaxy A27" not in samsung_dmx
    samsung_tgdd = await deals.handle("Samsung ở thế giới di động", OWNER, "telegram", True)
    assert 'Khuyến mãi có "Samsung" ở Thế Giới Di Động' in samsung_tgdd
    assert "Galaxy A27" in samsung_tgdd and "Samsung Inverter" not in samsung_tgdd
    tgdd = await deals.handle("tgdd", OWNER, "telegram", True)
    assert (
        "OPPO A6x" in tgdd and "Giảm ngay 2 triệu khi mua iPhone 18 Pro" in tgdd
    )  # bài + flash sale
    combo = await deals.handle("dmx máy lọc nước", OWNER, "telegram", True)
    assert 'Khuyến mãi có "máy lọc nước" ở Điện máy Xanh' in combo and "Kangaroo" not in combo
    assert "Máy lọc nước - Bỏ Cũ Lấy Mới" in combo
    group_kw = await deals.handle("tttm black friday", OWNER, "telegram", True)
    assert "(Trung tâm thương mại (TP.HCM))" in group_kw and "Gigamall:" in group_kw
    by_path = await deals.handle("tủ lạnh", OWNER, "telegram", True)
    assert "Samsung Inverter 382 lít" in by_path  # tên không có chữ tủ lạnh, link có /tu-lanh/
    group = await deals.handle("tttm", OWNER, "telegram", True)
    assert "Trung tâm thương mại" in group and "Gigamall:" in group
    keyword = await deals.handle("máy lọc nước", OWNER, "telegram", True)
    assert 'Khuyến mãi có "máy lọc nước"' in keyword and "Máy lọc nước" in keyword
    none = await deals.handle("xe máy điện", OWNER, "telegram", True)
    assert "chưa thấy khuyến mãi nào khớp" in none.lower()
    assert "ĐANG BẬT, gửi 8h" in await deals.handle("on 8", OWNER, "telegram", True)
    assert "ĐANG BẬT, gửi 7h" in await deals.handle("7h", OWNER, "telegram", True)
    assert "đang tắt" in await deals.handle("off", OWNER, "telegram", True)
    assert "từ 6h tới 22h" in await deals.handle("3", OWNER, "telegram", True)
    preview = await deals.handle("xem", OWNER, "telegram", True)
    assert preview.startswith("🛍️ (Xem thử)")
    status = await deals.handle("nguon", OWNER, "telegram", True)
    assert "Vincom (vincom.com.vn): ✅" in status and "Kho đang có" in status
    assert "chỉ dành cho chủ bot/admin" in await deals.handle("moi", MEMBER, "zalo", False)
    refreshed = await deals.handle("moi", OWNER, "telegram", True)
    assert "gom xong" in refreshed and "0 deal mới" in refreshed


@pytest.mark.asyncio
async def test_lenh_khuyenmai_thanh_vien_zalo_dung_cach_goi(world):
    # /khuyenmai lọc deal theo giờ THẬT (7 ngày gần nhất): gom theo NOW cố định thì từ
    # NOW + 7 ngày kho thành "trống" và test hỏng theo lịch.
    await collect.run(dt.datetime.now(VN) - dt.timedelta(hours=1))
    with reply_audience.use(reply_audience.ReplyAudience(address_form="cô")):
        text = await deals.handle("nothing-here-xyz", MEMBER, "zalo", False)
        assert "cô thử từ khoá khác" in text
        assert "cô nhận deal mới" in await deals.handle("off", MEMBER, "zalo", False)


def test_moi_nguon_co_item_re_khop_url_mau():
    sample_urls = {
        "dmx": "https://www.dienmayxanh.com/khuyen-mai/thang-samsung-1605536",
        "tgdd": "https://www.thegioididong.com/tin-tuc/giam-ngay-2-trieu-1598314",
        "cholon": "https://dienmaycholon.com/tin-khuyen-mai/doi-cu-lay-moi",
        "nguyenkim": "https://www.nguyenkim.com/bigbang-dai-tiec-gia-soc-IQFZ2452.b",
        "cellphones": "https://cellphones.com.vn/sforum/flash-sale-16h-30-11-2026",
        "hoangha": "https://hoanghamobile.com/tin-tuc/gio-vang-hoang-ha-mobile",
        "vincom": "https://vincom.com.vn/promotion/giovanni-black-friday",
        "lotte": "https://lottemart.com.vn/chi-nhanh-lotte-mart/adidas-black-friday-2026",
        "lotte_tin": "https://lottemart.com.vn/tin-tuc/uu-dai-tu-lotte-mart/hoan-100-000d",
        "gigamall": "https://gigamall.com.vn/vn/khuyen-mai-su-kien/khuyen-mai/black-friday",
        "vanhanh": "https://vanhanhmall.com/black-friday-van-hanh-mall",
        "tgdd_flash": "https://www.thegioididong.com/dtdd/samsung-galaxy-a27-5g?code=0131491005300",
        "dmx_flash": "https://www.dienmayxanh.com/tu-lanh/samsung-inverter-382-lit?code=3051097002133",
        "cholon_sale": "https://dienmaycholon.com/may-loc-nuoc/may-loc-nuoc-ro-hydrogen-kangaroo-kghp66",
    }
    for source in src.SOURCES:
        assert source.item_re.match(sample_urls[source.key]), source.key
    assert src.find_source("dien may xanh").key == "dmx" and src.find_group("mall") == "tttm"
    assert src.find_source("iphone") is None and src.find_group("iphone") is None


# ─── Giai đoạn 3: theo dõi từ khoá, mục bản tin sáng ─────────────────────────


@pytest.mark.asyncio
async def test_theo_doi_tu_khoa_them_bo_va_tran(world):
    from services.deals import watch

    assert "chưa theo dõi" in await deals.handle("theo", OWNER, "telegram", True)
    text = await deals.handle("theo iPhone 17 Pro", OWNER, "telegram", True)
    assert "«iPhone 17 Pro»" in text and "1. iPhone 17 Pro" in text
    assert "đã có trong danh sách" in await deals.handle(
        "theo iphone 17 pro", OWNER, "telegram", True
    )
    assert "dài hơn chút" in await deals.handle("theo a", OWNER, "telegram", True)
    await deals.handle("theo máy lạnh", OWNER, "telegram", True)
    assert await watch.get("telegram", OWNER) == ["iPhone 17 Pro", "máy lạnh"]
    assert "Đã bỏ theo dõi «iPhone 17 Pro»" in await deals.handle("bo 1", OWNER, "telegram", True)
    assert "Không thấy từ khoá" in await deals.handle("bỏ tủ lạnh", OWNER, "telegram", True)
    assert "Đã bỏ theo dõi «máy lạnh»" in await deals.handle("bỏ máy lạnh", OWNER, "telegram", True)
    for i in range(watch.MAX_KEYWORDS):
        await watch.add("telegram", OWNER, f"từ khoá {i}")
    assert "Tối đa" in await watch.add("telegram", OWNER, "quá trần")
    assert watch.parse('["a", 5, " máy  lạnh ", "máy lạnh"]') == ["máy lạnh"]


@pytest.mark.asyncio
async def test_gom_xong_bao_deal_moi_khop_tu_khoa(world, monkeypatch):
    from services.deals import watch

    await watch.add("telegram", OWNER, "máy lọc nước")
    await watch.add("telegram", OWNER, "vincom")
    offers: list[tuple] = []

    async def offer(channel, user_id, text, *, source, dedup=None, now=None, level=None):
        offers.append((channel, user_id, source, dedup, text))
        return True

    monkeypatch.setattr(notify_hub, "offer", offer)
    result = await delivery.collect_and_notify(NOW)
    assert result.inserted > 0
    assert len(offers) == 1
    channel, user_id, source, dedup, text = offers[0]
    assert (channel, user_id, source) == ("telegram", OWNER, "deals_watch")
    assert dedup.startswith("deals_watch:telegram:42:")
    assert text.startswith("🔔 Có khuyến mãi mới khớp từ khoá anh theo dõi (máy lọc nước, vincom)")
    assert "Máy lọc nước" in text and "Vincom:" in text
    assert text.count("\n   https://") <= 5
    assert notify_hub.SOURCES["deals_watch"].level == "urgent"
    # Gom lại cùng dữ liệu: không có deal mới -> không báo lại.
    await delivery.collect_and_notify(NOW + dt.timedelta(hours=6))
    assert len(offers) == 1
    # Thành viên Zalo theo dõi: cần user đang active, gọi đúng cách xưng hô.
    from channels import zalo_users

    user = SimpleNamespace(
        internal_user_id=MEMBER, external_id="zl-5", is_active=True, address_form="chị"
    )

    async def list_users():
        return [user]

    monkeypatch.setattr(zalo_users, "list_users", list_users)
    await watch.add("zalo", MEMBER, "black friday")
    await db.deals_upsert(
        [
            {
                "source": "gigamall",
                "group_key": "tttm",
                "url_key": "https://gigamall.com.vn/vn/khuyen-mai-su-kien/khuyen-mai/bf-2",
                "url": "https://gigamall.com.vn/vn/khuyen-mai-su-kien/khuyen-mai/bf-2",
                "title": "Black Friday đợt 2 giảm 70%",
                "summary": "",
                "discount_pct": 70,
                "score": 80,
                "published_at": None,
            }
        ],
        NOW,
    )
    rows = [r for r in world.db.deals.values() if "bf-2" in r["url_key"]]
    assert await watch.notify_new(rows, NOW) == 1
    assert offers[-1][0] == "zalo" and "chị theo dõi" in offers[-1][4]


@pytest.mark.asyncio
async def test_muc_khuyen_mai_trong_ban_tin_sang(world):
    from services import daily_commands, morning_brief

    await collect.run(NOW - dt.timedelta(hours=1))
    status = await daily_commands.bantin(OWNER, "khuyenmai on", "telegram")
    assert "khuyến mãi mới" in status
    settings = await morning_brief.get_settings("telegram", OWNER)
    assert settings.deals is True
    ctx = morning_brief.BriefContext(
        user_id=OWNER, channel="telegram", now=NOW, settings=settings, is_owner=True
    )
    section = morning_brief._SECTIONS["deals"]
    text = await section.build(ctx)
    assert (
        text.startswith("🛍️ Khuyến mãi mới") and text.count("\n   https://") <= delivery.BRIEF_ITEMS
    )
    assert "/khuyenmai off" not in text
    # Đã lên bản tin sáng -> bản tin 9h hôm nay không gửi lại.
    await delivery.set_enabled("telegram", OWNER, True, 9)
    assert await delivery.run_due(NOW) == 0 and world.telegram == []
    # Xem thử không đánh dấu; tắt mục thì không hiện.
    world.db.settings.pop(f"deals_sent:telegram:{OWNER}")
    preview = morning_brief.BriefContext(
        user_id=OWNER, channel="telegram", now=NOW, settings=settings, is_owner=True, preview=True
    )
    assert (await section.build(preview)) is not None
    assert f"deals_sent:telegram:{OWNER}" not in world.db.settings
    assert "khuyến mãi mới" not in await daily_commands.bantin(OWNER, "khuyenmai off", "telegram")
    off = await morning_brief.get_settings("telegram", OWNER)
    assert await section.build(replace_settings(ctx, off)) is None


def replace_settings(ctx, settings):
    from dataclasses import replace

    return replace(ctx, settings=settings)
