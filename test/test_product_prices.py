"""services/product_prices.py (/gia bằng code): bóc giá từng cửa hàng từ trang tìm kiếm,
khớp câu hỏi, bỏ máy cũ/phụ kiện, chọn rẻ nhất mỗi cửa hàng, định dạng; price_search đi
đường code trước, không ra mới tra web + AI."""

import datetime as dt
from types import SimpleNamespace

import pytest

import _price_samples as samples
from services import price_search
from services import product_prices as pp

NOW = dt.datetime(2026, 12, 2, 9, 30, tzinfo=pp.VN_TZ)
_PAGES = {
    "tgdd": samples.TGDD_SEARCH_MD,
    "dmx": samples.DMX_SEARCH_MD,
    "cps": samples.CPS_SEARCH_MD,
    "hh": samples.HH_SEARCH_MD,
}


def _all_offers():
    out = []
    for store, _, url in pp.STORES:
        out += pp.parse_store(store, _PAGES[store], url.format(q="x"))
    return out


def test_boc_gia_tung_cua_hang():
    tgdd = pp.parse_store("tgdd", samples.TGDD_SEARCH_MD, "https://www.thegioididong.com/")
    assert [(o.name, o.price, o.old_price, o.pct) for o in tgdd] == [
        ("Miếng dán kính cường lực Samsung Galaxy A56 AVA+", 90_000, 180_000, 50),
        ("Samsung Galaxy A56 5G 12GB/256GB", 9_490_000, 10_990_000, 14),
        ("Samsung Galaxy A56 5G 8GB/256GB", 8_990_000, None, None),  # không giảm vẫn là giá
    ]  # "Ngưng kinh doanh" không có giá -> bỏ
    dmx = pp.parse_store("dmx", samples.DMX_SEARCH_MD, "https://www.dienmayxanh.com/")
    assert [(o.name, o.price, o.old_price, o.pct) for o in dmx] == [
        ("Ốp lưng Galaxy A56 TPU PC Samsung", 234_000, 390_000, 40),
        ("Samsung Galaxy A56 5G 8GB/256GB", 9_190_000, 9_990_000, 8),
    ]
    assert dmx[1].url == "https://www.dienmayxanh.com/dien-thoai/samsung-galaxy-a56-8gb-256gb"
    cps = pp.parse_store("cps", samples.CPS_SEARCH_MD, "https://cellphones.com.vn/")
    assert [(o.name, o.price, o.old_price, o.status) for o in cps] == [
        ("Samsung Galaxy A56 5G 8GB 128GB", 8_990_000, 9_810_000, "Sắp về hàng"),
        ("Samsung Galaxy A56 5G 8GB 128GB - Cũ Đẹp", 6_990_000, 9_810_000, "Sắp về hàng"),
        ("Samsung Galaxy A56 5G 12GB 256GB", 10_490_000, None, ""),
    ]
    assert cps[0].pct == 8
    hh = pp.parse_store("hh", samples.HH_SEARCH_MD, "https://hoanghamobile.com/")
    assert [(o.name, o.price, o.old_price, o.pct) for o in hh] == [
        ("Samsung Galaxy A56 5G 8GB/128GB", 8_790_000, 9_990_000, 12),
        ("Samsung Galaxy S25 - 12GB/256GB - Máy cũ, TBH", 16_240_000, 22_990_000, 29),
    ]


def test_khop_cau_hoi_bo_may_cu_phu_kien_re_nhat_moi_cua_hang():
    chosen = pp.pick(_all_offers(), "samsung galaxy a56")
    assert [(o.store, o.price) for o in chosen] == [
        ("hh", 8_790_000),
        ("tgdd", 8_990_000),  # bằng giá: giữ thứ tự cửa hàng trong STORES
        ("cps", 8_990_000),
        ("dmx", 9_190_000),
        ("tgdd", 9_490_000),
        ("cps", 10_490_000),
    ]
    assert all("Cũ" not in o.name and "Ốp" not in o.name and "dán" not in o.name for o in chosen)
    # Hỏi đúng bản 12GB/256GB: chỉ máy đó; hỏi máy cũ thì có máy cũ; hỏi ốp lưng thì ra ốp.
    assert [o.name for o in pp.pick(_all_offers(), "galaxy a56 12gb 256gb")] == [
        "Samsung Galaxy A56 5G 12GB/256GB",
        "Samsung Galaxy A56 5G 12GB 256GB",
    ]
    assert [o.store for o in pp.pick(_all_offers(), "galaxy a56 cũ")] == ["cps"]
    assert [o.price for o in pp.pick(_all_offers(), "ốp lưng galaxy a56")] == [234_000]
    assert pp.pick(_all_offers(), "iphone 17") == []
    assert pp.matches_query(
        pp.Offer("x", "Samsung Galaxy A56 5G 8GB/128GB", 1, "u"), "a56 8gb/128gb"
    )


def test_dinh_dang_tra_loi():
    chosen = pp.pick(_all_offers(), "samsung galaxy a56")
    text = pp.format_offers("samsung galaxy a56", chosen, ["Hoàng Hà Mobile"], NOW)
    assert text.startswith('💰 Giá "samsung galaxy a56" lúc 09:30 02/12')
    assert (
        "🏨 Hoàng Hà Mobile — 8.790.000đ (-12%, cũ 9.990.000đ)\n   Samsung Galaxy A56 5G 8GB/128GB\n   https://hoanghamobile.com/dien-thoai-di-dong/samsung-galaxy-a56"
        in text
    )
    assert "🏨 CellphoneS — 8.990.000đ (-8%, cũ 9.810.000đ, sắp về hàng)" in text
    assert "🏨 Thế Giới Di Động — 8.990.000đ\n" in text
    assert "🔥 Rẻ nhất: Hoàng Hà Mobile 8.790.000đ" in text
    assert "chưa đọc được Hoàng Hà Mobile" in text and "chưa gồm ưu đãi thẻ" in text


@pytest.mark.asyncio
async def test_gia_di_duong_code_truoc_khong_ra_moi_tavily(monkeypatch):
    from ai import orchestrator, tavily_client

    pages = dict(_PAGES)

    async def fetch_jina(url):
        for store, _, template in pp.STORES:
            if url.split("?", 1)[0] == template.split("?", 1)[0]:
                if store == "hh":
                    raise pp.SourceError("HTTP 503")
                return pages[store].encode()
        raise AssertionError(url)

    monkeypatch.setattr(pp, "fetch_jina", fetch_jina)
    calls = {"tavily": 0, "ai": 0}

    async def tavily(*a, **k):
        calls["tavily"] += 1
        raise tavily_client.TavilyError("không nên gọi")

    async def ask(*a, **k):
        calls["ai"] += 1
        return SimpleNamespace(text="AI trả lời", used_fallback=False)

    monkeypatch.setattr(tavily_client, "search_results", tavily)
    monkeypatch.setattr(orchestrator, "ask", ask)
    text, used_fallback = await price_search.search_price("samsung galaxy a56")
    assert text.startswith("💰 Giá") and "CellphoneS — 8.990.000đ" in text and not used_fallback
    assert calls == {"tavily": 0, "ai": 0}
    # Không món nào khớp -> đường cũ (Tavily lỗi -> AI tự tra web).
    text, _ = await price_search.search_price("máy giặt LG 10kg")
    assert text == "AI trả lời" and calls["tavily"] == 1 and calls["ai"] == 1
