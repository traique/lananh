"""Mẫu trang khuyến mãi rút gọn từ nguồn thật (khảo sát 01/12/2026) cho test
services/deals - không gọi mạng. Giữ đúng cấu trúc link/tiêu đề/nhiễu của từng trang."""

# Jina Reader markdown của dienmayxanh.com/khuyen-mai: ảnh lồng trong link (alt = tiêu đề),
# chữ trong link dính "1 ngày trước", thuộc tính title của link là tiêu đề sạch; menu
# "img menu ..." và link vay tiền là nhiễu.
DMX_MD = """Title: Khuyến mãi điện máy - Hàng ngàn ưu đãi giảm giá, quà tặng | Tin khuyến mãi

URL Source: https://www.dienmayxanh.com/khuyen-mai

Markdown Content:
[![Image 1: img menu](https://cdnv2.tgdd.vn/a.png) Flash sale giảm đến 50%](https://www.dienmayxanh.com/flashsale)
*   [![Image 10: img menu](https://cdnv2.tgdd.vn/b.png) Vay tiền mặt CAKE](https://www.dienmayxanh.com/khuyen-mai/vay-tieu-dung-qua-ngan-hang-so-cake-1234567)
*   [![Image 284: GIẢM THÊM 1 TRIỆU KHI MUA BẾP TỪ ÂM TẠI ĐIỆN MÁY XANH](https://www.dienmayxanh.com/khuyen-mai)GIẢM THÊM 1 TRIỆU KHI MUA BẾP TỪ ÂM TẠI ĐIỆN MÁY XANH 1 ngày trước](https://www.dienmayxanh.com/khuyen-mai/tang-phieu-mua-hang-pmh-giam-500k-khi-mua-bep-tu-1576949 "GIẢM THÊM 1 TRIỆU KHI MUA BẾP TỪ ÂM TẠI ĐIỆN MÁY XANH")  
*   [![Image 285: Khuyến mãi máy lọc nước tháng 12 tại Điện máy XANH - Giá ưu đãi, trả chậm 0%, tặng tủ lạnh mini](https://www.dienmayxanh.com/khuyen-mai)Khuyến mãi máy lọc nước tháng 12 tại Điện máy XANH - Giá ưu đãi, trả chậm 0%, tặng tủ lạnh mini 1 ngày trước](https://www.dienmayxanh.com/khuyen-mai/khuyen-mai-may-loc-nuoc-thang-4-tai-dien-may-xanh-1576380 "Khuyến mãi máy lọc nước tháng 12 tại Điện máy XANH - Giá ưu đãi, trả chậm 0%, tặng tủ lạnh mini")  
*   [![Image 286: Máy lọc nước - Bỏ Cũ Lấy Mới: Giảm thêm 1 - 3 triệu trong tháng 12](https://www.dienmayxanh.com/khuyen-mai)Máy lọc nước - Bỏ Cũ Lấy Mới: Giảm thêm 1 - 3 triệu trong tháng 12 1 ngày trước](https://www.dienmayxanh.com/khuyen-mai/may-loc-nuoc-bo-cu-lay-moi-giam-them-1595356 "Máy lọc nước - Bỏ Cũ Lấy Mới: Giảm thêm 1 - 3 triệu trong tháng 12")  

[1](https://www.dienmayxanh.com/khuyen-mai?p=1 "Trang 1")[2](https://www.dienmayxanh.com/khuyen-mai?p=2 "Trang 2")
"""

# thegioididong.com/tin-tuc/tin-khuyen-mai/31 qua Jina: cùng 1 bài có 2 dạng link - ảnh +
# "### Tiêu đề ... Tên tác giả 4 ngày trước" và "### [Tiêu đề](url)" sạch.
TGDD_MD = """Title: Tin khuyến mãi

URL Source: https://www.thegioididong.com/tin-tuc/tin-khuyen-mai/31

Markdown Content:
# #Khuyến mãi

*   [![Image 126](https://cdnv2.tgdd.vn/thumb.jpg) ### Ngày Đen Bật Đèn tại TGDĐ và ĐMX: 3 ngày bán hàng cực rẻ, đồng giá từ 50K Vinh Mai 5 ngày trước](https://www.thegioididong.com/tin-tuc/ngay-den-bat-den-tai-tgdd-va-dmx-1605549)
*   [![Image 127](https://cdnv2.tgdd.vn/thumb2.jpg) ### Chính sách Bảo hành Quốc tế 24 tháng cho Xiaomi 18 Pro Vinh Mai 6 ngày trước](https://www.thegioididong.com/tin-tuc/bao-hanh-xiaomi-18-pro-1603991)
*   ### [Giảm ngay 2 triệu khi mua iPhone 18 Pro series với thẻ tín dụng VIB](https://www.thegioididong.com/tin-tuc/giam-ngay-2-000-000d-khi-mua-voi-the-tin-dung-vib-1598314)
*   [![Image 137](blob:http://localhost/x) ### Giảm ngay 2 triệu khi mua iPhone 18 Pro series với thẻ tín dụng VIB Vinh Mai 4 ngày trước](https://www.thegioididong.com/tin-tuc/giam-ngay-2-000-000d-khi-mua-voi-the-tin-dung-vib-1598314)
[#Khuyến Mãi](https://www.thegioididong.com/tin-tuc/tin-khuyen-mai/31)
"""

# Sforum "Khuyến mãi sốc" qua Jina: link ảnh (alt = tiêu đề) + link chữ "### [..](..)";
# link chuyên mục và bài không phải khuyến mãi là nhiễu.
SFORUM_MD = """Title: Khuyến mãi sốc

URL Source: https://cellphones.com.vn/sforum/khuyen-mai-soc

Markdown Content:
[Khuyến mãi](https://cellphones.com.vn/sforum/khuyen-mai-soc)
[![Image 2: CellphoneS Flash Sale chiều 30/11: Cơ hội mua đồ công nghệ giá hời chỉ từ 199K!](https://cdn-media.sforum.vn/cover.jpg)](https://cellphones.com.vn/sforum/flash-sale-chieu-30-11-2026)
### [CellphoneS Flash Sale chiều 30/11: Cơ hội mua đồ công nghệ giá hời chỉ từ 199K!](https://cellphones.com.vn/sforum/flash-sale-chieu-30-11-2026)
[Tin khuyến mãi](https://cellphones.com.vn/sforum/khuyen-mai-soc)
### [Deal hot Black Friday sáng 30/11: Màn hình gaming, Tivi 4K giảm giá đến 36%](https://cellphones.com.vn/sforum/flash-sale-sang-30-11-2026)
### [Mua laptop sử dụng CPU AMD, nhận ngay gói vật phẩm World of Warships](https://cellphones.com.vn/sforum/mua-laptop-amd-nhan-vat-pham)
### [Thủ thuật - Hỏi đáp](https://cellphones.com.vn/sforum/thu-thuat)
"""

# vanhanhmall.com/uu-dai-vhm/ qua Jina: menu "###### ..." ngắn, bài "##### TIÊU ĐỀ THỂ LỆ
# CHƯƠNG TRÌNH ..." dính thể lệ; bài ghi năm cũ.
VANHANH_MD = """Title: Ưu đãi

URL Source: https://vanhanhmall.com/uu-dai-vhm/

Markdown Content:
*   [![Image 3](https://vanhanhmall.com/clock.png) ###### Giờ hoạt động](https://vanhanhmall.com/gio-mo-cua/)  [![Image 4](https://vanhanhmall.com/icon.png) ###### Tiện ích](https://vanhanhmall.com/tien-ich/)
[ƯU ĐÃI](https://vanhanhmall.com/uu-dai-vhm/)
[![Image 7](https://vanhanhmall.com/wp-content/uploads/2026/11/a-400x400.png) ##### BLACK FRIDAY VẠN HẠNH MALL: ƯU ĐÃI CHẠM ĐỈNH – GIẢM ĐẾN 70% THỂ LỆ CHƯƠNG TRÌNH KHUYẾN MÃI BLACK FRIDAY Tên chương trình: BLACK FRIDAY Thời gian khuyến mãi: từ ngày 25/11...](https://vanhanhmall.com/black-friday-van-hanh-mall/)
[![Image 8](https://vanhanhmall.com/wp-content/uploads/2024/11/b-400x400.png) ##### THỂ LỆ CTKM MUA SẮM VÀ NHẬN QUÀ BÁNH TRUNG THU KIDO THÁNG 8/2024 THỂ LỆ CHƯƠNG TRÌNH KHUYẾN MÃI ...](https://vanhanhmall.com/ctkm-trung-thu-kido-2024/)
"""

# dienmaycholon.com/tin-khuyen-mai: slider ảnh (alt chung chung), nhãn ngắn ở menu, bài
# nổi bật có ngày + lượt xem dính sau tiêu đề, bài "cảnh báo lừa đảo" không phải khuyến mãi.
CHOLON_HTML = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Tin khuyến mãi</title></head>
<body>
<div class="swiper-slide"><a href="https://dienmaycholon.com/khuyen-mai/ngay-ruc-lua-giam-kinh-hoang"><img alt="banner khuyến mãi desktop (3)" src="/a.jpg"></a></div>
<ul class="menu">
<li><a href="https://dienmaycholon.com/khuyen-mai/ngay-ruc-lua-giam-kinh-hoang">Ngày Rực Lửa Giảm Kinh Hoàng</a></li>
<li><a href="/tin-khuyen-mai/dai-tiec-voucher-online-nhan-uu-dai-ngap-tran-tu-dien-may-cho-lon">Giảm đến 3.5 triệu</a></li>
<li><a href="/tin-khuyen-mai/dich-vu-thu-ho-chi-ho">Dịch Vụ Thu Hộ</a></li>
<li><a href="/tin-khuyen-mai#khuyen-mai-hot">Khuyến mãi hot</a></li>
</ul>
<div class="featured-main-article"><a href="/tin-khuyen-mai/dien-may-cho-lon-bao-ve-khach-hang-kenh-chinh-thuc-canh-bao-gia-mao"><img alt="ĐIỆN MÁY CHỢ LỚN BẢO VỆ KHÁCH HÀNG: CẢNH BÁO GIẢ MẠO" src="/b.jpg">ĐIỆN MÁY CHỢ LỚN BẢO VỆ KHÁCH HÀNG: CẢNH BÁO GIẢ MẠO 31/12/2021 969150</a></div>
<div class="sub-article-item"><a href="/tin-khuyen-mai/dai-tiec-voucher-online-nhan-uu-dai-ngap-tran-tu-dien-may-cho-lon"><img alt="Đại Tiệc Voucher Online - Nhận Ưu Đãi Ngập Tràn từ Điện Máy Chợ Lớn" src="/c.jpg">Đại Tiệc Voucher Online - Nhận Ưu Đãi Ngập Tràn từ Điện Máy Chợ Lớn 22 giờ trước 195</a></div>
<div class="sub-article-item"><a href="/tin-khuyen-mai/uu-dai-cung-home-credit-tiet-kiem-400000d-khi-mua-sam-tai-dien-may-cho-lon"><img alt="Ưu Đãi Cùng Home Credit - Tiết Kiệm 400.000đ Khi Mua Sắm Tại Điện Máy Chợ Lớn" src="/d.jpg">Ưu Đãi Cùng Home Credit - Tiết Kiệm 400.000đ Khi Mua Sắm Tại Điện Máy Chợ Lớn 2 ngày trước 88</a></div>
<a href="https://dienmaycholon.com/tin-khuyen-mai?page=2">Trang sau</a>
</body></html>"""

# nguyenkim.com/blog/khuyen-mai-dich-vu-nguyen-kim: link bài ".../<slug>-XXXX0000.b", alt sạch,
# chữ dính ngày + sapo; bài khai trương không phải khuyến mãi.
NGUYENKIM_HTML = """<!doctype html><html lang="vi"><head><meta charset="utf-8"></head><body>
<a href="/hang-xin-gia-hoi-sieu-deal-mua-le-hoi-AWJC1122.b"><img alt="HÀNG XỊN GIÁ HỜI – SIÊU DEAL MÙA LỄ HỘI" src="/a.jpg"></a>
<a href="/hang-xin-gia-hoi-sieu-deal-mua-le-hoi-AWJC1122.b">HÀNG XỊN GIÁ HỜI – SIÊU DEAL MÙA LỄ HỘI 30/11/2026 30/11/2026</a>
<a href="/khai-truong-nguyen-kim-hung-yen-VZGU5383.b">KHAI TRƯƠNG NGUYỄN KIM HƯNG YÊN 10/11/2026 10/11/2026</a>
<a href="/chuong-trinh-dat-truoc-thap-giat-say-toshiba-t40-YDSV4776.b"><img alt="Chương Trình Đặt Trước Tháp Giặt Sấy Toshiba T40" src="/b.jpg"></a>
<a href="/chuong-trinh-dat-truoc-thap-giat-say-toshiba-t40-YDSV4776.b">Chương Trình Đặt Trước Tháp Giặt Sấy Toshiba T40 05/10/2026 Nhằm mang đến những trải nghiệm tốt nhất, Nguyễn Kim tặng ngay bộ quà</a>
<a href="/mua-2-trieu-tang-2-trieu-JZEB3126.b">MUA 2 TRIỆU TẶNG 2 TRIỆU 07/09/2026 Ưu đãi kịch nóc khi giá trị quà tặng lên đến 14 triệu</a>
<a href="/blog/khuyen-mai-dich-vu-nguyen-kim">Khuyến mãi - Dịch vụ</a>
</body></html>"""

# vincom.com.vn/uu-dai: mỗi bài 2 thẻ a (ảnh alt + chữ), lặp lại ở 2 khối.
VINCOM_HTML = """<!doctype html><html lang="vi"><head><meta charset="utf-8"></head><body>
<div class="card text-left"><a href="/promotion/nitori-black-friday-deals-tai-vincom-uu-dai-toi-da-50-do-gia-dung-den-30-11"><img alt="Nitori Black Friday Deals tại Vincom: Ưu đãi tối đa 50% đồ gia dụng đến 30/11" src="/a.jpg"></a>
<div class="card-body"><a href="/promotion/nitori-black-friday-deals-tai-vincom-uu-dai-toi-da-50-do-gia-dung-den-30-11">Nitori Black Friday Deals tại Vincom: Ưu đãi tối đa 50% đồ gia dụng đến 30/11</a></div></div>
<div class="card"><a href="/promotion/ivy-moda-black-friday-tai-vincom-sale-20-30-toan-bo-san-pham-den-het-30-11"><img alt="IVY moda Black Friday tại Vincom: Sale 20 – 30% toàn bộ sản phẩm đến hết 30/11" src="/b.jpg"></a>
<div class="card-body"><a href="/promotion/ivy-moda-black-friday-tai-vincom-sale-20-30-toan-bo-san-pham-den-het-30-11">IVY moda Black Friday tại Vincom: Sale 20 – 30% toàn bộ sản phẩm đến hết 30/11</a></div></div>
<a href="/promotion/nitori-black-friday-deals-tai-vincom-uu-dai-toi-da-50-do-gia-dung-den-30-11">Nitori Black Friday Deals tại Vincom: Ưu đãi tối đa 50% đồ gia dụng đến 30/11</a>
<a href="/uu-dai">Xem tất cả</a><a href="/tin-tuc-su-kien">Tin tức sự kiện</a>
</body></html>"""

# lottemart.com.vn/khuyen-mai-gian-hang/: bài chỉ có ảnh (alt = tiêu đề) trong .pt-cv-ifield;
# menu có bài "cho thuê mặt bằng" cùng dạng URL.
LOTTE_HTML = """<!doctype html><html lang="vi"><head><meta charset="utf-8"></head><body>
<li class="menu-item"><a href="https://lottemart.com.vn/chi-nhanh-lotte-mart/cho-thue-mat-bang-lotte-mart/">CHO THUÊ MẶT BẰNG KINH DOANH</a></li>
<div class="pt-cv-ifield"><a href="https://lottemart.com.vn/chi-nhanh-lotte-mart/don-mua-le-hoi-anta-x2-deal-hoi/"><img alt="ĐÓN MÙA LỄ HỘI, ANTA X2 DEAL HỜI | GIẢM TỚI 50%, TẶNG TIỀN MẶT TỚI 500K" src="/a.jpg"></a></div>
<div class="pt-cv-ifield"><a href="https://lottemart.com.vn/chi-nhanh-lotte-mart/kids-box-combo-ve-mua-3-tang-1/"><img alt="KID'S BOX - COMBO VÉ MUA 3 TẶNG 1, MUA 5 TẶNG 2" src="/b.jpg"></a></div>
</body></html>"""

# gigamall.com.vn/vn/khuyen-mai-su-kien/khuyen-mai/: link chữ thuần, có link chuyên mục.
GIGAMALL_HTML = """<!doctype html><html lang="vi"><head><meta charset="utf-8"></head><body>
<a href="/vn/khuyen-mai-su-kien/khuyen-mai/">Khuyến mãi</a>
<a href="/vn/khuyen-mai-su-kien/khuyen-mai/black-friday-giam-den-90-chi-tu-49000d/">Black Friday giảm đến 90% chỉ từ 49.000đ</a>
<a href="/vn/khuyen-mai-su-kien/khuyen-mai/doi-diem-ngay-rinh-non-xinh/">Đổi điểm ngay - Rinh nón xinh, nâng tầm phong cách cùng App Gigamall</a>
<a href="/vn/khuyen-mai-su-kien/clip-trai-nghiem/co-gi-hap-dan-tai-le-hoi/">Có gì hấp dẫn tại lễ hội</a>
</body></html>"""

# Feed WordPress chuyên mục Khuyến mãi của Hoàng Hà: có bài khuyến mãi, bài sự kiện, bài
# chính sách bảo hành và bài khai trương; mô tả HTML.
HOANGHA_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Khuyến mãi &#8211; HoangHaMobile</title>
<item><title>Mở bán Xiaomi 18 Pro Series tại Hoàng Hà Mobile: Giảm ngay 500.000đ, bốc thăm may mắn</title>
<link>https://hoanghamobile.com/tin-tuc/mo-ban-xiaomi-18-pro-series/</link>
<pubDate>Mon, 30 Nov 2026 09:10:22 +0000</pubDate>
<description><![CDATA[<p>Từ 01/12, giảm ngay 500.000đ khi đặt trước <b>Xiaomi 18 Pro</b>.</p>]]></description></item>
<item><title>CHƯƠNG TRÌNH BẢO HÀNH PREMIUM DÀNH CHO XIAOMI 18 PRO</title>
<link>https://hoanghamobile.com/tin-tuc/chuong-trinh-bao-hanh-premium/</link>
<pubDate>Sun, 29 Nov 2026 03:00:00 +0000</pubDate><description>Bảo hành</description></item>
<item><title>Tưng bừng khai trương Hoàng Hà Mobile Pleiku: Săn phụ kiện chỉ từ 19K</title>
<link>https://hoanghamobile.com/tin-tuc/khai-truong-pleiku/</link>
<pubDate>Sat, 28 Nov 2026 03:00:00 +0000</pubDate><description>Khai trương</description></item>
</channel></rss>"""

# Feed "Ưu đãi từ LOTTE MART": 1 bài mới, 1 bài hướng dẫn, 1 bài đăng từ năm trước.
LOTTE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Ưu đãi từ LOTTE MART</title>
<item><title>HOÀN 100.000Đ VỚI HÓA ĐƠN TỪ 1 TRIỆU CHO THẺ THANH TOÁN QUỐC TẾ VIB</title>
<link>https://lottemart.com.vn/tin-tuc/uu-dai-tu-lotte-mart/hoan-100-000d-vib/</link>
<pubDate>Fri, 27 Nov 2026 02:00:00 +0000</pubDate><description>Hoàn tiền</description></item>
<item><title>HƯỚNG DẪN ĐĂNG KÝ THÀNH VIÊN LOTTE MART</title>
<link>https://lottemart.com.vn/tin-tuc/huong-dan-dang-ky-thanh-vien/</link>
<pubDate>Fri, 27 Nov 2026 01:00:00 +0000</pubDate><description>Hướng dẫn</description></item>
<item><title>Chi tiêu thả ga, nhận ngay 100.000 VND tại LOTTE MART cùng Eximbank</title>
<link>https://lottemart.com.vn/tin-tuc/eximbank-100k/</link>
<pubDate>Tue, 05 Aug 2025 01:00:00 +0000</pubDate><description>Cũ</description></item>
</channel></rss>"""

# Trang chặn bot (Cloudflare) Jina trả về với HTTP 200.
ANTIBOT_MD = """Title: Just a moment...

URL Source: https://aeonmall-vietnam.com/

Markdown Content:
## Performing security verification
"""

# Flash sale MWG qua Jina (thegioididong.com/flashsale, dienmayxanh.com/flashsale): mỗi sản
# phẩm 1 dòng "[Tên](url "Tên")[thông số](url)[giá](url)[~~giá cũ~~-x%](url)"; món không
# ghi giá cũ (không giảm) và dòng không có giá bị bỏ.
TGDD_FLASH_MD = """Title: Flash sale

URL Source: https://www.thegioididong.com/flashsale

Markdown Content:
[![Image 111: OPPO A6x 4GB/128GB](https://img.tgdd.vn/a.jpg)](https://www.thegioididong.com/dtdd/oppo-a6x-4gb-128gb?code=0131491005005)

Trả chậm 0% trả trước 0đ

[OPPO A6x 4GB/128GB](https://www.thegioididong.com/dtdd/oppo-a6x-4gb-128gb?code=0131491005005 "OPPO A6x 4GB/128GB")[HD+ 6.75"](https://www.thegioididong.com/dtdd/oppo-a6x-4gb-128gb?code=0131491005005)[7.490.000đ](https://www.thegioididong.com/dtdd/oppo-a6x-4gb-128gb?code=0131491005005)[~~7.990.000đ~~-6%](https://www.thegioididong.com/dtdd/oppo-a6x-4gb-128gb?code=0131491005005)

[4.9•Đã bán 195,9k](https://www.thegioididong.com/dtdd/oppo-a6x-4gb-128gb?code=0131491005005)
[Samsung Galaxy A27 5G 8GB/128GB](https://www.thegioididong.com/dtdd/samsung-galaxy-a27-5g?code=0131491005300 "Samsung Galaxy A27 5G 8GB/128GB")[Full HD+ 6.7"](https://www.thegioididong.com/dtdd/samsung-galaxy-a27-5g?code=0131491005300)[5.990.000đ](https://www.thegioididong.com/dtdd/samsung-galaxy-a27-5g?code=0131491005300)[~~8.490.000đ~~-29%](https://www.thegioididong.com/dtdd/samsung-galaxy-a27-5g?code=0131491005300)
[AirPods 5](https://www.thegioididong.com/tai-nghe/airpods-5?code=0166400000038 "AirPods 5")[3.590.000đ](https://www.thegioididong.com/tai-nghe/airpods-5?code=0166400000038)
[Voucher](https://www.thegioididong.com/dang-nhap?callback=/ca-nhan/vi-voucher)
"""

DMX_FLASH_MD = """Title: Flash sale

URL Source: https://www.dienmayxanh.com/flashsale

Markdown Content:
[Samsung Inverter 382 lít RT38CG6584B1SV](https://www.dienmayxanh.com/tu-lanh/samsung-inverter-382-lit-rt38cg6584b1sv?code=3051097002133 "Samsung Inverter 382 lít RT38CG6584B1SV")[9.290.000đ](https://www.dienmayxanh.com/tu-lanh/samsung-inverter-382-lit-rt38cg6584b1sv?code=3051097002133)[~~14.690.000đ~~-36%](https://www.dienmayxanh.com/tu-lanh/samsung-inverter-382-lit-rt38cg6584b1sv?code=3051097002133)
[Nồi cơm điện tử Sunhouse 1.8 lít SHD8911](https://www.dienmayxanh.com/noi-com-dien/noi-com-dien-tu-sunhouse-18-lit-shd8911?code=4844158000211 "Nồi cơm điện tử Sunhouse 1.8 lít SHD8911")[790.000đ](https://www.dienmayxanh.com/noi-com-dien/noi-com-dien-tu-sunhouse-18-lit-shd8911?code=4844158000211)[~~2.170.000đ~~-63%](https://www.dienmayxanh.com/noi-com-dien/noi-com-dien-tu-sunhouse-18-lit-shd8911?code=4844158000211)
"""

# Điện Máy Chợ Lớn: /khuyen-mai chuyển tới trang chiến dịch; mỗi sản phẩm là 1 link gồm
# "### Tên giá₫ -x% giá cũ ₫ Quà ... Đã bán ...", ảnh lồng trong link.
CHOLON_SALE_MD = """Title: Thánh giá rẻ giảm đến 50%

URL Source: https://dienmaycholon.com/khuyen-mai

Markdown Content:
*   [Trả Chậm 0% | Trả trước 0Đ ![Image 32: Máy Lọc Nước RO Hydrogen Kangaroo KGHP66](https://tb.dienmaycholon.vn/a.png) ![Image 33: Quạt](https://tb.dienmaycholon.vn/b.png) ### Kangaroo Máy Lọc Nước RO Hydrogen KGHP66 3.599.000₫ -36% 5.590.000 ₫ Quà 12,000,000đ 4.9 • Đã bán 7.8K](https://dienmaycholon.com/may-loc-nuoc/may-loc-nuoc-ro-hydrogen-kangaroo-kghp66 "Máy Lọc Nước RO Hydrogen Kangaroo KGHP66")[So sánh](javascript:;)
*   [Trả Chậm 0% | Trả trước 0Đ ![Image 39: Bếp Candy](https://tb.dienmaycholon.vn/c.png) ### Candy Bếp Ba Hồng Ngoại Điện Từ CMI732N/1 - Xuất Xứ Bồ Đào Nha 3.990.000₫ -64% 10.990.000 ₫ 4.8 • Đã bán 1.2K](https://dienmaycholon.com/bep-tu-hong-ngoai/bep-ba-hong-ngoai-dien-tu-candy-cmi732n-1)
*   [Trả Chậm 0% | Trả trước 0Đ ### Máy không giảm 1.000.000₫](https://dienmaycholon.com/khac/may-khong-giam)
"""
