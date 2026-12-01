# Kế hoạch: bản tin khuyến mãi, voucher điện máy và trung tâm thương mại

Trạng thái: **đã làm giai đoạn 1 + 2** (01/12/2026, bản 1.7.0, nhánh `ccr-82ab8fb1-y1gnpp`)
theo quyết định của chủ bot ở mục 7: được tải thử trang, TP.HCM, mở cho thành viên Zalo, thuần
code + tra web, KHÔNG AI. Kết quả khảo sát nguồn và những gì khác với kế hoạch ở mục 0; tài
liệu sử dụng ở `docs/tro-ly.md` mục "Khuyến mãi".

## 0. Kết quả thực hiện

| Nguồn | Cách đọc | Ghi chú khảo sát 01/12/2026 |
|---|---|---|
| Điện máy Xanh | Jina Reader (`/khuyen-mai`) | trang chặn IP máy chủ (reset TLS), Jina đọc được |
| Thế Giới Di Động | Jina Reader (`/tin-tuc/tin-khuyen-mai/31`) | `/khuyen-mai` render JS ("Loading promotion"), dùng chuyên mục tin khuyến mãi |
| Điện Máy Chợ Lớn | HTML `/tin-khuyen-mai` | `/khuyen-mai` chuyển hướng tới chiến dịch đang chạy |
| Nguyễn Kim | HTML `/blog/khuyen-mai-dich-vu-nguyen-kim` | `/khuyen-mai` 404, trang `khuyen-mai-NKPA1468.b` là danh mục cũ |
| CellphoneS | Jina Reader Sforum `/khuyen-mai-soc` | `/danh-sach-khuyen-mai` là trang sản phẩm; `sforum.cellphones.com.vn` không phân giải |
| Hoàng Hà Mobile | RSS chuyên mục khuyến mãi | WordPress, lẫn tin sự kiện nên vẫn lọc từ khoá |
| Vincom | HTML `/uu-dai` | link `/promotion/<slug>`, ảnh alt = tiêu đề |
| Lotte Mart | HTML `/khuyen-mai-gian-hang/` + RSS ưu đãi | RSS giữ bài cả năm -> bỏ bài quá 60 ngày |
| Gigamall | HTML `/vn/khuyen-mai-su-kien/khuyen-mai/` | |
| Vạn Hạnh Mall | Jina Reader `/uu-dai-vhm/` | chặn IP máy chủ (403); trang liệt kê cả chương trình cũ -> bỏ bài ghi năm cũ |
| TGDĐ / ĐMX flash sale | Jina Reader `/flashsale` | từng sản phẩm kèm giá sau giảm, giá cũ, % giảm (1.7.1) |
| Chợ Lớn chiến dịch | Jina Reader `/khuyen-mai` (chuyển tới chiến dịch) | sản phẩm kèm giá; HTML trực tiếp không có giá (JS) |
| Hoàng Hà deal-hot, CellphoneS flash-sale | - | sản phẩm render JS, Jina không thấy giá |
| AEON Mall | - | Cloudflare chặn cả Jina |
| Crescent Mall | - | bài chỉ có ảnh, không tiêu đề |
| GO!/Big C | - | catalogue ảnh 1,3 MB |
| FPT Shop | - | 403 |

Khác với kế hoạch ban đầu: không có tầng RSS tin tức công nghệ (tầng B) vì nguồn chính thức
đã đủ; không có AI chọn deal (chủ bot chọn thuần code); Tavily chỉ là dự phòng khi nguồn lỗi.
Giai đoạn 3 đã làm (01/12/2026): theo dõi từ khoá `/khuyenmai theo`, mục "Khuyến mãi mới"
trong bản tin sáng `/bantin khuyenmai on`; thêm trang web `/khuyen-mai` và mọi nguồn thử cả 2
đường trực tiếp/Jina để IP Render bị chặn một đường vẫn đọc được. Cùng đợt: bản tin AI 8h30
(`services/ai_news.py`, `docs/tro-ly.md` mục "Bản tin AI").

Việc chủ bot cần làm khi deploy: migration 034 tự chạy; không cần đặt biến mới (đều có mặc
định); `/khuyenmai` lần đầu sẽ gom ở nền 1-2 phút. Lệnh không có trong danh sách "/" của
Telegram vì danh sách đã chạm trần 100 lệnh của Telegram.

## 1. Mục tiêu

Lan Anh chủ động gửi các chương trình khuyến mãi, giảm giá, voucher "hot" nhất của:

- Chuỗi điện máy / điện thoại: Thế Giới Di Động, Điện máy Xanh, Điện Máy Chợ Lớn,
  Nguyễn Kim, CellphoneS, Hoàng Hà Mobile (có thể thêm FPT Shop, Di Động Việt).
- Trung tâm thương mại: Vincom, AEON Mall, Lotte Mart, GO! (Big C cũ), Crescent Mall,
  Saigon Centre... (danh sách chốt ở mục 7).

Ba cách dùng:

1. **Bản tin khuyến mãi hằng ngày** (`/khuyenmai on [giờ]`, mặc định 9h): chỉ gửi deal
   MỚI từ lần gửi trước; không có gì mới thì im lặng. Đi qua `services/notify_hub`
   (mức NORMAL, tin tổng hợp - tôn trọng giờ yên lặng).
2. **Tra tay** `/khuyenmai`, `/khuyenmai <từ khoá>` (iphone, máy lạnh, vincom),
   `/khuyenmai <nguồn>` (dmx, tgdd, cellphones, hoangha, nguyenkim, cholon, tttm) - lấy
   từ kho deal đã gom (không gọi mạng nếu kho còn mới), `/khuyenmai moi` ép gom lại.
   Hỏi tự nhiên: "có khuyến mãi gì hot không", "điện máy xanh đang giảm gì" đi
   `services/nl_commands` (đường code, không tốn AI).
3. **Theo dõi từ khoá** (giai đoạn 3, tuỳ chọn): `/khuyenmai theo iphone 17` -> có deal
   mới khớp thì báo ngay sau lượt gom.

## 2. Những gì repo đã có và sẽ tái dùng (không dựng lại)

| Việc | Tái dùng |
|---|---|
| Đọc RSS có lọc tuổi tin, User-Agent trình duyệt | `services/web_reader.read_rss` |
| Tải HTML có trần byte, cache 1 bản/nguồn, cache lỗi 60 s | `services/vn_market_data.fetch` + `cached` (như `fuel_prices.py`) |
| Đọc trang nặng JS thành markdown (dự phòng) | `services/web_reader.read_url` (Jina Reader) |
| Tìm web có `topic="news"`, `time_range` | `ai/tavily_client.search_results` (cần thêm `include_domains`) |
| Chuẩn hoá link, bỏ utm/fbclid | `core/urls.normalize_url` (chuyển `_url_key` từ `morning_news` sang đây) |
| So trùng tiêu đề gần giống | `services/facebook_dedup.text_similarity` |
| 1 lượt AI JSON rẻ (Groq trước, Gemini dự phòng) | `ai/orchestrator.utility_json` + `ai.timeouts.bounded` |
| Rào dữ liệu ngoài trước khi đưa AI | `core/untrusted.wrap_untrusted` |
| Gửi chủ động, gom tin, giờ yên lặng, dedup theo ngày | `services/notify_hub.offer(source="deals")` |
| Cài đặt riêng từng người, xoá khi `/zaloxoa` | `services/personal_settings` (thêm prefix `deals:`) |
| Vòng gửi 15 phút + khung gửi bù 3 giờ, guard ngày đã gửi | mẫu `services/morning_brief.run_due` |
| Giám sát job quá hạn | `services/watchdog.daily_job_checks` |
| Bảng lệnh 3 kênh, trợ giúp, câu hỏi tự nhiên | `services/command_catalog` + `nl_commands` |
| Dọn dữ liệu cũ | `services/db_maintenance.RETENTION_RULES` |

## 3. Nguồn dữ liệu - ba tầng, tự rơi xuống tầng dưới khi tầng trên lỗi

Tra web (01/12/2026) không thấy nhà bán lẻ nào công bố RSS khuyến mãi; chỉ thấy các
trang khuyến mãi HTML. Vì vậy mỗi nguồn là 1 "plugin" nhỏ, có sức khoẻ riêng.

**Tầng A - trang khuyến mãi chính thức (HTML, parser riêng, ưu tiên nhất)**

| Nguồn | URL dự kiến | Ghi chú |
|---|---|---|
| Điện máy Xanh | `dienmayxanh.com/khuyen-mai` | Cùng nền MWG với TGDĐ -> 1 parser dùng chung |
| Thế Giới Di Động | `thegioididong.com/khuyen-mai` | như trên |
| Hoàng Hà Mobile | `hoanghamobile.com/tin-tuc/` | WordPress -> thử `/feed` (RSS) trước, HTML sau |
| CellphoneS | `cellphones.com.vn/khuyen-mai` hoặc Sforum `/feed` | Trang chính render JS -> có thể phải qua Jina |
| Nguyễn Kim | `nguyenkim.com/khuyen-mai` | |
| Điện Máy Chợ Lớn | `dienmaycholon.com/khuyen-mai` | |
| Vincom / AEON / Lotte / GO! | trang "Ưu đãi" từng chuỗi | AEON mỗi mall 1 site -> chọn theo thành phố |

Mỗi parser trả `Deal(source, title, url, summary, discount_pct, price, old_price,
valid_until, published)`; parse bằng BeautifulSoup đã có trong requirements, body tối đa
1 MB, timeout 15 s, chạy TUẦN TỰ từng nguồn (RAM 512 MB), tối đa 30 deal/nguồn.

**Tầng B - RSS tin tức công nghệ/tiêu dùng** (GenK, Sforum, VnExpress Số hoá, Tuổi Trẻ
Nhịp sống số...), chỉ giữ bài có từ khoá khuyến mãi/giảm giá/voucher/sale/ưu đãi/flash
sale. Rẻ, bền, nhưng cho "bài về deal" chứ không phải deal có cấu trúc.

**Tầng C - Tavily** `topic="news"`, `time_range="week"`, `include_domains` theo nhóm
nguồn, truy vấn "khuyến mãi <tên> tháng <M>". Chỉ chạy khi tầng A của nguồn đó lỗi, trần
`DEALS_TAVILY_MAX_PER_DAY` (đề xuất 4 lượt/ngày = 120/tháng trong 1.000 miễn phí).

Sức khoẻ nguồn: lỗi `DEALS_SOURCE_DEAD_DAYS` (3) ngày liền -> báo chủ bot 1 lần (như
`morning_news:feed_health`), tự im khi nguồn sống lại.

**Điều tôi chưa kiểm chứng được** (AGENTS.md cấm lệnh mạng khi chưa hỏi): cấu trúc HTML
thật của từng trang, trang nào chặn bot (Cloudflare) với IP Render, trang nào render
JS. Đây là rủi ro lớn nhất của tính năng và là lý do có tầng B/C.

## 4. Luồng xử lý

```text
gom (2-3 lần/ngày: 8h30, 13h, 19h)        kho deal (bảng deals, 30 ngày)
  tầng A -> B -> C  ──parse──> Deal ──dedup──> INSERT ... ON CONFLICT (url_key) UPDATE last_seen
                                               │
         ┌─────────────────────────────────────┴──────────────────────┐
  9h bản tin khuyến mãi (deal first_seen sau lần gửi trước)    /khuyenmai [lọc] (đọc kho)
  xếp hạng "hot" bằng code (+1 lượt AI JSON tuỳ chọn)         không gọi AI, không gọi mạng
  notify_hub NORMAL, dedup "deals:<kênh>:<uid>:<ngày>"
```

- **Dedup**: `url_key` (chuẩn hoá link) là khoá chính; thêm so tiêu đề gần giống
  (`facebook_dedup.text_similarity` >= 0,85 trong cùng nguồn) để bài đăng lại không
  thành deal mới.
- **Xếp hạng "hot nhất" bằng code** (tất định, test được): % giảm đọc từ tiêu đề/mô tả
  ("giảm 50%", "-30%", "sập giá"), từ khoá mạnh (flash sale, voucher, mã giảm, 0đ, trả góp
  0%, tặng), độ mới (first_seen hôm nay), nguồn (chuỗi lớn > bài báo), hạn sắp hết.
- **AI tuỳ chọn** (`DEALS_AI_SUMMARY`, mặc định bật cho bản tin, 1 lượt/ngày toàn bot):
  như `morning_news` - mỗi deal gắn ID, model CHỈ chọn ID và viết 1 dòng/deal, code lấy
  lại tiêu đề + URL thật; dữ liệu bọc `wrap_untrusted`; AI lỗi/quá hạn -> dùng bản xếp
  hạng code. Không bao giờ để AI tự viết link hay con số không có trong nguồn (kiểm số
  như `_NUMBER_RE` của morning_news).
- **Định dạng tin** (Zalo chữ thuần, Telegram/Zoom markdown nhẹ, tối đa 10 deal /
  ~3.000 ký tự):

```text
🛍️ KHUYẾN MÃI HOT HÔM NAY (01/12)
📱 Điện máy, điện thoại
1. Điện máy Xanh: Giảm tới 50% máy lạnh, tặng công lắp đặt (tới 07/12)
   https://www.dienmayxanh.com/khuyen-mai/...
2. CellphoneS: iPhone 17 giảm 3 triệu, trả góp 0% ...
🏬 Trung tâm thương mại
3. Vincom: Lễ hội mua sắm cuối năm, voucher 200k khi hoá đơn 2 triệu ...
Nhắn "khuyến mãi iphone" để lọc, /khuyenmai off để tắt.
```

## 5. Thay đổi theo file

**Mới**

- `services/deals/__init__.py` - facade: `collect()`, `top()`, `build_notice()`, `start()`,
  `stop()`, cài đặt từng người.
- `services/deals/sources.py` - danh bạ nguồn (`DealSource`: key, nhãn, nhóm, kind
  rss|html|search, url, parser) + sức khoẻ nguồn.
- `services/deals/parsers.py` - parser HTML từng nhà bán lẻ, lọc RSS theo từ khoá, đọc
  kết quả Tavily; mọi parser nhận bytes/str, không gọi mạng (test bằng fixture).
- `services/deals/rank.py` - đọc % giảm, giá, hạn; điểm "hot"; lọc theo từ khoá/nguồn.
- `services/deals/format.py` - dựng tin theo kênh; prompt AI chọn deal + kiểm lại.
- `services/deals/delivery.py` - vòng gom + vòng gửi 9h (mẫu `morning_brief.run_due`),
  guard `deals_sent:<kênh>:<uid>`, trần `DEALS_MAX_MEMBERS` người Zalo.
- `core/repositories/deals.py` - SQL: upsert deal, đọc theo khoảng thời gian/từ khoá/nguồn,
  xoá cũ. Facade `db.deals_*` trong `core/database.py`.
- `migrations/034_deals.sql` - bảng `deals(id, source, group_key, url_key UNIQUE, url, title,
  summary, discount_pct, price, old_price, valid_until, published_at, first_seen, last_seen,
  score)`, index `(first_seen)`, `(source, first_seen)`; chạy
  `python -m core.migrations --write-lock`, commit `migrations.lock`.
- `handlers/deal_commands.py` - `/khuyenmai` Telegram (mỏng, gọi service).
- `test/test_deals_*.py` + `test/data/deals/*.html` (HTML mẫu từng trang, cắt gọn).

**Sửa**

- `services/command_catalog.py` - 1 dòng `khuyenmai` (LOOKUP/PERSONAL, roles all, both),
  topic `doi_song`, từ khoá nl; `test/test_command_table.py` cập nhật ảnh chụp.
- `services/channel_command_service.py` - `@_handles("khuyenmai")` cho Zalo/Zoom.
- `services/nl_commands/builders_personal.py` (`cmd_khuyenmai`, mẫu câu "có khuyến mãi gì",
  "deal <nguồn>") và `builders_settings.py` (`set_khuyenmai` on|off|giờ).
- `services/notify_hub.py` - thêm `SOURCES["deals"] = SourceSpec("Khuyến mãi", NORMAL, digest=True)`.
- `services/personal_settings.py` - prefix `deals:`, `deals_sent:`, `deals_watch:`; thêm vào
  `zalo_user_keys` để `/zaloxoa` xoá đủ.
- `services/watchdog.py` - `daily_job_checks` thêm job gom và job gửi.
- `services/db_maintenance.py` - rule `RETENTION_DEALS_DAYS` (30).
- `ai/tavily_client.py` - tham số `include_domains` (API Tavily có sẵn).
- `services/morning_news.py` -> chuyển `_url_key` sang `core/urls.url_key` (giữ alias).
- `bot_app.py` - `deals.start()/stop()`, đăng ký callback gửi Telegram.
- `core/config.py`, `.env.example`, `render.yaml`, `docs/tro-ly.md`, `README.md` (cấu
  trúc + lệnh), `CHANGELOG.md` mục `1.7.0`.

**Biến môi trường mới** (đều có mặc định, không bắt buộc đặt trên Render):
`DEALS_ENABLED=1`, `DEALS_HOUR_VN=9`, `DEALS_COLLECT_HOURS=8,13,19`,
`DEALS_SOURCES=` (trống = tất cả; csv key để tắt bớt), `DEALS_MAX_ITEMS=10`,
`DEALS_AI_SUMMARY=1`, `DEALS_TAVILY_MAX_PER_DAY=4`, `DEALS_MAX_MEMBERS=20`,
`DEALS_SOURCE_DEAD_DAYS=3`, `RETENTION_DEALS_DAYS=30`, `DEALS_CITY=hcm` (chọn mall).

## 6. Giai đoạn và độ lớn

| Giai đoạn | Nội dung | Độ lớn |
|---|---|---|
| 1 | Khung: bảng deals + migration, danh bạ nguồn, tầng B (RSS lọc từ khoá) + tầng C (Tavily), xếp hạng code, `/khuyenmai` 3 kênh, bản tin 9h qua notify_hub, watchdog, test, docs, CHANGELOG | M (1-2 ngày) |
| 2 | Tầng A: parser HTML từng nhà bán lẻ (cần HTML mẫu thật - xem câu hỏi 1), sức khoẻ nguồn, AI chọn deal 1 lượt/ngày | M-L (phụ thuộc số trang chặn bot) |
| 3 | Theo dõi từ khoá `/khuyenmai theo ...`, mục "Khuyến mãi" cắm vào bản tin sáng `/bantin khuyenmai on` | S-M |

Giai đoạn 1 chạy được ngay bằng hạ tầng sẵn có và cho thấy hình hài tin nhắn; giai
đoạn 2 nâng chất lượng từng nguồn, nguồn nào parse được thì thay dần tầng B/C.

Kiểm tra trước khi mở PR: `ruff check .`, `ruff format` các file mới, `pytest -q`,
`pyright`, `python -m core.migrations`, test SQL PGlite cho migration 034
(`TEST_PGLITE=1 pytest -q test/test_migrations.py`), gateway không đổi.

## 7. Câu hỏi cần anh quyết trước khi code

1. **Mạng**: AGENTS.md cấm lệnh mạng khi chưa hỏi. Anh cho phép tôi tải thử trang khuyến
   mãi của 6 chuỗi + các mall (chỉ GET, lưu HTML mẫu vào `test/data/deals/`) để viết
   parser tầng A không? Nếu không, giai đoạn 2 cần anh chạy `curl` ở máy anh và gửi file.
2. **Danh sách trung tâm thương mại và thành phố** (ưu đãi mall theo địa điểm): HCM?
   Vincom + AEON (Tân Phú, Bình Tân) + Lotte Mart + GO! + Crescent Mall?
3. **Ai nhận**: chỉ anh (Telegram + Zoom), hay mở cho thành viên Zalo tự bật
   (`DEALS_MAX_MEMBERS`)?
4. **Nhịp**: 1 bản tin/ngày 9h (đề xuất) hay 2 lần (sáng + tối)?
5. **AI**: dùng 1 lượt AI/ngày để chọn và viết lời cho deal, hay thuần code (ít tốn, câu
   khô hơn)?
6. **Tavily**: đồng ý trần 4 lượt/ngày (~120/tháng) cho nguồn dự phòng?
7. **Giai đoạn 3** (theo dõi từ khoá, mục trong bản tin sáng) có làm trong đợt này không?
8. Thêm FPT Shop, Di Động Việt, Lazada/Shopee flash sale vào danh sách không? (Shopee từng
   bị gỡ khỏi repo ở migration 009 vì cần trình duyệt tự động - tôi đề xuất KHÔNG.)
