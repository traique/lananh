"""services/deals: bóc link + tiêu đề từ HTML/markdown/RSS của từng nguồn, dọn tiêu đề,
lọc khuyến mãi, đọc % giảm, chấm điểm, dựng tin - thuần code, không mạng."""

import datetime as dt
from zoneinfo import ZoneInfo

import _deal_samples as samples
from services.deals import format as fmt
from services.deals import parsers, rank
from services.deals import sources as src

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = dt.datetime(2026, 12, 1, 9, 0, tzinfo=VN)


def _titles(key, body, kind):
    return [c.title for c in parsers.extract(src.by_key(key), body, kind)]


def test_dmx_markdown_lay_tieu_de_sach_tu_thuoc_tinh_title():
    items = parsers.extract(src.by_key("dmx"), samples.DMX_MD, "markdown")
    titles = [c.title for c in items]
    # Alt ảnh menu ("img menu") là nhiễu bị bỏ; chữ "Vay tiền mặt CAKE" còn lại qua parser
    # nhưng rank loại vì không phải khuyến mãi.
    assert titles == [
        "Vay tiền mặt CAKE",
        "GIẢM THÊM 1 TRIỆU KHI MUA BẾP TỪ ÂM TẠI ĐIỆN MÁY XANH",
        "Khuyến mãi máy lọc nước tháng 12 tại Điện máy XANH - Giá ưu đãi, trả chậm 0%, tặng tủ lạnh mini",
        "Máy lọc nước - Bỏ Cũ Lấy Mới: Giảm thêm 1 - 3 triệu trong tháng 12",
    ]
    # Link menu/phân trang/flashsale không khớp item_re; "1 ngày trước" không dính vào tiêu đề.
    assert all(c.url.startswith("https://www.dienmayxanh.com/khuyen-mai/") for c in items)
    assert [rank.is_promo(c.title, src.by_key("dmx")) for c in items] == [False, True, True, True]


def test_tgdd_markdown_chon_ban_tieu_de_khong_dinh_ten_tac_gia():
    titles = _titles("tgdd", samples.TGDD_MD, "markdown")
    assert titles == [
        "Ngày Đen Bật Đèn tại TGDĐ và ĐMX: 3 ngày bán hàng cực rẻ, đồng giá từ 50K Vinh Mai",
        "Chính sách Bảo hành Quốc tế 24 tháng cho Xiaomi 18 Pro Vinh Mai",
        "Giảm ngay 2 triệu khi mua iPhone 18 Pro series với thẻ tín dụng VIB",
    ]
    tgdd = src.by_key("tgdd")
    assert [rank.is_promo(t, tgdd) for t in titles] == [True, False, True]


def test_sforum_markdown_bo_link_chuyen_muc_va_bai_khong_khuyen_mai():
    items = parsers.extract(src.by_key("cellphones"), samples.SFORUM_MD, "markdown")
    assert [c.url.rsplit("/", 1)[1] for c in items] == [
        "flash-sale-chieu-30-11-2026",
        "flash-sale-sang-30-11-2026",
        "mua-laptop-amd-nhan-vat-pham",
        "thu-thuat",
    ]
    assert items[0].title.startswith("CellphoneS Flash Sale chiều 30/11")
    source = src.by_key("cellphones")
    # Link chuyên mục "Thủ thuật - Hỏi đáp" đủ dài để qua parser nhưng không phải khuyến mãi.
    assert [rank.is_promo(c.title, source) for c in items] == [True, True, True, False]


def test_vanhanh_markdown_cat_phan_the_le_va_bo_bai_nam_cu():
    items = parsers.extract(src.by_key("vanhanh"), samples.VANHANH_MD, "markdown")
    titles = [c.title for c in items]
    assert "BLACK FRIDAY VẠN HẠNH MALL: ƯU ĐÃI CHẠM ĐỈNH – GIẢM ĐẾN 70%" in titles
    assert all("Thể lệ chương trình" not in t and "THỂ LỆ CHƯƠNG TRÌNH" not in t for t in titles)
    assert "Giờ hoạt động" not in titles  # menu ngắn
    stale = [t for t in titles if rank.is_stale(t, NOW)]
    assert stale == ["THỂ LỆ CTKM MUA SẮM VÀ NHẬN QUÀ BÁNH TRUNG THU KIDO THÁNG 8/2024"]


def test_cholon_html_uu_tien_alt_sach_bo_ngay_va_luot_xem():
    items = parsers.extract(src.by_key("cholon"), samples.CHOLON_HTML, "html")
    by_slug = {c.url.rsplit("/", 1)[1]: c.title for c in items}
    assert (
        by_slug["ngay-ruc-lua-giam-kinh-hoang"] == "Ngày Rực Lửa Giảm Kinh Hoàng"
    )  # alt banner bị bỏ
    assert (
        by_slug["dai-tiec-voucher-online-nhan-uu-dai-ngap-tran-tu-dien-may-cho-lon"]
        == "Đại Tiệc Voucher Online - Nhận Ưu Đãi Ngập Tràn từ Điện Máy Chợ Lớn"
    )
    assert by_slug[
        "uu-dai-cung-home-credit-tiet-kiem-400000d-khi-mua-sam-tai-dien-may-cho-lon"
    ].endswith("Điện Máy Chợ Lớn")
    assert "dich-vu-thu-ho-chi-ho" not in by_slug  # tiêu đề ngắn
    cholon = src.by_key("cholon")
    assert not rank.is_promo(
        by_slug["dien-may-cho-lon-bao-ve-khach-hang-kenh-chinh-thuc-canh-bao-gia-mao"], cholon
    )
    assert rank.is_promo(by_slug["ngay-ruc-lua-giam-kinh-hoang"], cholon)


def test_nguyenkim_html_bo_sapo_sau_ngay_dang():
    items = parsers.extract(src.by_key("nguyenkim"), samples.NGUYENKIM_HTML, "html")
    titles = {c.url.rsplit("/", 1)[1]: c.title for c in items}
    assert (
        titles["hang-xin-gia-hoi-sieu-deal-mua-le-hoi-AWJC1122.b"]
        == "HÀNG XỊN GIÁ HỜI – SIÊU DEAL MÙA LỄ HỘI"
    )
    assert titles["chuong-trinh-dat-truoc-thap-giat-say-toshiba-t40-YDSV4776.b"] == (
        "Chương Trình Đặt Trước Tháp Giặt Sấy Toshiba T40"
    )
    assert titles["mua-2-trieu-tang-2-trieu-JZEB3126.b"] == "MUA 2 TRIỆU TẶNG 2 TRIỆU"
    assert "khuyen-mai-dich-vu-nguyen-kim" not in titles
    nk = src.by_key("nguyenkim")
    assert not rank.is_promo("KHAI TRƯƠNG NGUYỄN KIM HƯNG YÊN", nk)
    assert rank.is_promo(titles["mua-2-trieu-tang-2-trieu-JZEB3126.b"], nk)


def test_vincom_lotte_gigamall_html():
    vincom = _titles("vincom", samples.VINCOM_HTML, "html")
    assert vincom == [
        "Nitori Black Friday Deals tại Vincom: Ưu đãi tối đa 50% đồ gia dụng đến 30/11",
        "IVY moda Black Friday tại Vincom: Sale 20 – 30% toàn bộ sản phẩm đến hết 30/11",
    ]
    lotte = _titles("lotte", samples.LOTTE_HTML, "html")
    assert lotte[1].startswith("ĐÓN MÙA LỄ HỘI, ANTA X2 DEAL HỜI") and len(lotte) == 3
    assert [rank.is_promo(t, src.by_key("lotte")) for t in lotte] == [False, True, True]
    giga = _titles("gigamall", samples.GIGAMALL_HTML, "html")
    assert giga == [
        "Black Friday giảm đến 90% chỉ từ 49.000đ",
        "Đổi điểm ngay - Rinh nón xinh, nâng tầm phong cách cùng App Gigamall",
    ]


def test_rss_hoang_ha_va_lotte():
    items = parsers.extract(src.by_key("hoangha"), samples.HOANGHA_RSS.encode(), "rss")
    assert [c.url.rsplit("/", 1)[1] for c in items] == [
        "mo-ban-xiaomi-18-pro-series",
        "chuong-trinh-bao-hanh-premium",
        "khai-truong-pleiku",
    ]
    assert items[0].summary == "Từ 01/12, giảm ngay 500.000đ khi đặt trước Xiaomi 18 Pro."
    assert items[0].published == dt.datetime(2026, 11, 30, 9, 10, 22, tzinfo=dt.timezone.utc)
    hoangha = src.by_key("hoangha")
    assert [rank.is_promo(c.title, hoangha) for c in items] == [True, False, False]
    lotte = parsers.extract(src.by_key("lotte_tin"), samples.LOTTE_RSS.encode(), "rss")
    assert [rank.is_promo(c.title, src.by_key("lotte_tin")) for c in lotte] == [True, False, True]


def test_clean_title_cac_ca():
    assert parsers.clean_title("  ###  Tiêu đề   đây  1 ngày trước ") == "Tiêu đề đây"
    assert parsers.clean_title("Bài cũ 31/12/2021 969150") == "Bài cũ"
    assert (
        parsers.clean_title("Giảm thêm 1 - 3 triệu trong tháng 12")
        == "Giảm thêm 1 - 3 triệu trong tháng 12"
    )
    assert (
        parsers.clean_title("TIÊU ĐỀ CHƯƠNG TRÌNH 05/10/2026 Nhằm mang đến")
        == "TIÊU ĐỀ CHƯƠNG TRÌNH"
    )
    assert parsers.clean_title("x" * 200).__len__() == 150


def test_discount_va_diem():
    assert rank.discount_pct("Ưu đãi tối đa 50% đồ gia dụng") == 50
    assert rank.discount_pct("Sale 20 – 30% toàn bộ sản phẩm") == 30
    assert rank.discount_pct("Giảm thêm 6% khi mua kèm") == 6
    assert rank.discount_pct("Tặng PMH 2 triệu") is None
    vincom = src.by_key("vincom")
    hot = parsers.Candidate(
        "https://vincom.com.vn/promotion/a", "Black Friday: Flash sale giảm đến 50%"
    )
    mild = parsers.Candidate("https://vincom.com.vn/promotion/b", "Ưu đãi thành viên tháng 12")
    bank = parsers.Candidate("https://vincom.com.vn/promotion/c", "Giảm 10% với thẻ tín dụng VIB")
    assert (
        rank.base_score(hot, vincom) > rank.base_score(mild, vincom) > rank.base_score(bank, vincom)
    )


def test_pick_top_moi_nguon_toi_da_3_va_uu_tien_deal_moi():
    rows = [
        {"source": "vincom", "group_key": "tttm", "title": f"Deal {i}", "score": 50 - i,
         "first_seen": NOW - dt.timedelta(days=3)}
        for i in range(6)
    ] + [
        {"source": "dmx", "group_key": "dien_may", "title": "Mới", "score": 45, "first_seen": NOW}
    ]  # fmt: skip
    chosen = rank.pick_top(rows, NOW, 5)
    assert [r["title"] for r in chosen] == ["Mới", "Deal 0", "Deal 1", "Deal 2"]
    assert rank.matches({"title": "Máy lạnh Daikin giảm 30%"}, "may lanh")
    assert not rank.matches({"title": "Tủ lạnh"}, "máy lạnh")


def test_render_gom_theo_nhom_va_cat_khi_dai():
    rows = [
        {"source": "vincom", "group_key": "tttm", "title": "Nitori giảm 50%", "url": "https://v/1",
         "discount_pct": 50},
        {"source": "dmx", "group_key": "dien_may", "title": "Bếp từ giảm 1 triệu", "url": "https://d/1",
         "discount_pct": None},
    ]  # fmt: skip
    text = fmt.render(rows, NOW, footer="chân")
    assert text.splitlines()[0] == "🛍️ KHUYẾN MÃI HOT 01/12"
    assert text.index("📱 Điện máy") < text.index("🏬 Trung tâm thương mại")
    assert "1. Điện máy Xanh: Bếp từ giảm 1 triệu\n   https://d/1" in text
    assert "2. Vincom: Nitori giảm 50%\n   https://v/1" in text
    assert text.endswith("chân")
    many = [dict(rows[1], url=f"https://d/{i}", title=f"Deal số {i} " * 5) for i in range(40)]
    short = fmt.render(many, NOW, max_chars=600)
    assert len(short) <= 700 and "deal nữa" in short


# ─── Sản phẩm đang giảm (flash sale, trang chiến dịch) ───────────────────────


def test_products_tu_flash_sale_mwg_va_cho_lon():
    tgdd = parsers.extract_products(src.by_key("tgdd_flash"), samples.TGDD_FLASH_MD)
    assert [(p.name, p.price, p.old_price, p.pct) for p in tgdd] == [
        ("OPPO A6x 4GB/128GB", 7_490_000, 7_990_000, 6),
        ("Samsung Galaxy A27 5G 8GB/128GB", 5_990_000, 8_490_000, 29),
    ]  # AirPods không ghi giá cũ -> không phải deal; link voucher không có giá
    assert (
        tgdd[1].url == "https://www.thegioididong.com/dtdd/samsung-galaxy-a27-5g?code=0131491005300"
    )
    dmx = parsers.extract_products(src.by_key("dmx_flash"), samples.DMX_FLASH_MD)
    assert [(p.name[:20], p.pct) for p in dmx] == [
        ("Samsung Inverter 382", 36),
        ("Nồi cơm điện tử Sunh", 63),
    ]
    cholon = parsers.extract_products(src.by_key("cholon_sale"), samples.CHOLON_SALE_MD)
    assert [(p.name, p.price, p.old_price, p.pct) for p in cholon] == [
        ("Máy Lọc Nước RO Hydrogen Kangaroo KGHP66", 3_599_000, 5_590_000, 36),  # title attr
        (
            "Candy Bếp Ba Hồng Ngoại Điện Từ CMI732N/1 - Xuất Xứ Bồ Đào Nha",
            3_990_000,
            10_990_000,
            64,
        ),
    ]
    assert (
        cholon[0].url
        == "https://dienmaycholon.com/may-loc-nuoc/may-loc-nuoc-ro-hydrogen-kangaroo-kghp66"
    )
    assert rank.product_score(29, 2_500_000) == 29 * 2 + 20
    assert rank.product_score(6, 500_000) == 12 + 5


def test_tieu_de_khong_bi_noi_doi_alt_anh_va_chu():
    md = (
        "[![Image 2: Flash Sale Black Friday 29/11: Loạt laptop, tivi giảm đến 71%](https://x/c.jpg) "
        "Flash Sale Black Friday 29/11: Loạt laptop, tivi giảm đến 71%]"
        "(https://cellphones.com.vn/sforum/flash-sale-sang-29-11-2026)"
    )
    items = parsers.extract(src.by_key("cellphones"), md, "markdown")
    assert [c.title for c in items] == [
        "Flash Sale Black Friday 29/11: Loạt laptop, tivi giảm đến 71%"
    ]
    assert (
        parsers.clean_title("Nitori giảm 50% đồ gia dụng Nitori giảm 50% đồ gia dụng")
        == "Nitori giảm 50% đồ gia dụng"
    )


def test_render_san_pham_truoc_chuong_trinh_sau():
    rows = [
        {"source": "vincom", "group_key": "tttm", "title": "Nitori giảm 50%", "url": "https://v/1",
         "discount_pct": 50},
        {"source": "tgdd_flash", "group_key": "dien_may", "title": "Samsung Galaxy A27 5G 8GB/128GB",
         "url": "https://t/1", "discount_pct": 29, "kind": "product", "price": 5_990_000,
         "old_price": 8_490_000},
        {"source": "cellphones", "group_key": "dien_may", "title": "Flash sale tối 29/11 giảm sâu",
         "url": "https://c/1", "discount_pct": None},
    ]  # fmt: skip
    text = fmt.render(rows, NOW)
    assert (
        "1. Samsung Galaxy A27 5G 8GB/128GB: 5.990.000đ (-29%, cũ 8.490.000đ) · Thế Giới Di Động\n   https://t/1"
        in text
    )
    assert (
        text.index("📱 Sản phẩm đang giảm sâu")
        < text.index("🎯 Chương trình đang chạy")
        < text.index("🏬 Trung tâm")
    )
    assert "2. CellphoneS: Flash sale tối 29/11 giảm sâu" in text and "3. Vincom: Nitori" in text
