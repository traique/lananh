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


def test_tach_noi_ban_dau_hoac_cuoi_cau():
    from services import retail_stores as rs

    cases = {
        "samsung s26 fe dienmaycholon": ("cholon", "samsung s26 fe"),
        "tgdd iPhone 17": ("tgdd", "iPhone 17"),
        "iPhone 17 ở thế giới di động": ("tgdd", "iPhone 17"),
        "Máy lạnh Daikin Điện Máy Xanh": ("dmx", "Máy lạnh Daikin"),
        "tivi tại dienmayxanh.com": ("dmx", "tivi"),
        "laptop fpt shop": ("fpt", "laptop"),
        "dienmaycholon": ("cholon", ""),
        "samsung galaxy a56": (None, "samsung galaxy a56"),
        "xanh lá": (None, "xanh lá"),  # chỉ khớp tên trọn vẹn
    }
    for text, (key, rest) in cases.items():
        store, product = rs.split_store(text)
        assert ((store.key if store else None), product) == (key, rest), text


@pytest.mark.asyncio
async def test_gia_o_mot_cua_hang_co_duong_code_chi_doc_trang_do(monkeypatch):
    from ai import orchestrator, tavily_client

    fetched = []

    async def fetch_jina(url):
        fetched.append(url)
        return samples.DMX_SEARCH_MD.encode()

    async def no_web(*a, **k):
        raise AssertionError("không nên tra web khi trang cửa hàng đã có giá")

    monkeypatch.setattr(pp, "fetch_jina", fetch_jina)
    monkeypatch.setattr(tavily_client, "search_results", no_web)
    monkeypatch.setattr(orchestrator, "ask", no_web)
    text, used_fallback = await price_search.search_price("samsung galaxy a56 dienmayxanh")
    assert [u.split("?", 1)[0] for u in fetched] == ["https://www.dienmayxanh.com/tim-kiem"]
    assert "key=samsung%20galaxy%20a56" in fetched[0]  # tên nơi bán không lọt vào từ khoá
    assert text.startswith('💰 Giá "samsung galaxy a56" ở Điện máy Xanh')
    assert "Điện máy Xanh — 9.190.000đ" in text and "Rẻ nhất:" not in text
    assert "Thế Giới Di Động" not in text and not used_fallback


@pytest.mark.asyncio
async def test_gia_o_cua_hang_chua_co_duong_code_tra_web_trong_ten_mien(monkeypatch):
    from ai import orchestrator, tavily_client
    from services import web_search

    async def fetch_jina(url):
        raise AssertionError("Chợ Lớn chưa có đường code, không đọc trang cửa hàng khác")

    tavily_calls = []
    asks = []
    results = {"ok": True}

    async def tavily(query, **kwargs):
        tavily_calls.append((query, kwargs))
        return SimpleNamespace(results=(), unique_domains=set())

    async def ask(instruction, **kwargs):
        asks.append((instruction, kwargs))
        return SimpleNamespace(text="Giá ở Chợ Lớn", used_fallback=False)

    monkeypatch.setattr(pp, "fetch_jina", fetch_jina)
    monkeypatch.setattr(tavily_client, "search_results", tavily)
    monkeypatch.setattr(tavily_client, "format_search_results", lambda r: "KẾT QUẢ MẪU")
    monkeypatch.setattr(web_search, "is_tavily_quality_sufficient", lambda r, **k: results["ok"])
    monkeypatch.setattr(orchestrator, "ask", ask)

    text, _ = await price_search.search_price("samsung s26 fe dienmaycholon")
    assert text == "Giá ở Chợ Lớn"
    query, kwargs = tavily_calls[0]
    assert query == "giá samsung s26 fe Điện Máy Chợ Lớn"
    assert kwargs["include_domains"] == ["dienmaycholon.com"]
    instruction, ask_kwargs = asks[0]
    assert "Điện Máy Chợ Lớn (dienmaycholon.com)" in instruction and "KẾT QUẢ MẪU" in instruction
    assert '"samsung s26 fe"' in instruction and 'dienmaycholon"' not in instruction
    assert not ask_kwargs.get("enable_search")

    # Tavily không có kết quả trên trang đó -> AI tự tra web, vẫn chỉ trong tên miền đó.
    results["ok"] = False
    await price_search.search_price("tủ lạnh LG ở chợ lớn")
    instruction, ask_kwargs = asks[-1]
    assert "site:dienmaycholon.com" in instruction and '"tủ lạnh LG"' in instruction
    assert ask_kwargs["enable_search"] and ask_kwargs["require_real_search"]


@pytest.mark.asyncio
async def test_gia_chi_ghi_noi_ban_thi_hoi_ten_san_pham(monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("không tra gì khi thiếu tên sản phẩm")

    monkeypatch.setattr(pp, "fetch_jina", boom)
    text, _ = await price_search.search_price("dienmaycholon")
    assert "tên sản phẩm cần tra giá ở Điện Máy Chợ Lớn" in text
    assert "/gia samsung galaxy s26 dienmaycholon" in text
