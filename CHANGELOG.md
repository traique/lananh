# Lịch sử phiên bản Lan Anh

Bản mới nhất nằm trên cùng. Bot đọc chính file này (`core/version.py`) để biết số
phiên bản đang chạy (`/status`, `/phienban`) và soạn tin "đã lên bản mới" gửi chủ bot
qua Telegram + Zoom sau mỗi lần deploy.

Quy ước:

- Mỗi PR làm đổi hành vi bot thêm 1 mục mới ở ĐẦU danh sách: dòng `## X.Y.Z - YYYY-MM-DD`
  rồi các dòng `- ...` viết cho người dùng đọc (ngắn, không thuật ngữ code).
- Tăng Y khi có tính năng mới, Z khi chỉ sửa lỗi, X khi thay đổi lớn làm đổi cách dùng cũ.
- Các bản 0.x được đánh số lại sau, gom theo các PR đã merge (#1 - #46).

## 1.11.0 - 2026-12-10

- /fb_link <post_id> auto: bot tự tạo link affiliate cho mọi link Shopee của bài chờ duyệt qua
  web lcta (dùng Affiliate ID của anh) và lưu lại, không phải vào Shopee Affiliate tạo rồi
  nhập tay nữa.
- Link nào lcta không tạo được thì bot liệt kê kèm lý do để nhập tay như cũ bằng
  /fb_link <post_id> <source_url> <affiliate_url>; bài vẫn chưa đăng được khi còn thiếu link.
- Cần đặt LCTA_API_KEY trên Render; chưa đặt thì bot báo và mọi cách nhập tay /fb_link vẫn
  dùng như trước.

## 1.10.0 - 2026-12-03

- Theo dõi nhóm và kênh Telegram (kể cả riêng tư) bằng chính tài khoản Telegram của anh:
  /nhomtl xem các nhóm/kênh đang ở, /themnhomtl <số> để theo dõi (kênh công khai chưa tham
  gia thì /themnhomtl @tênkênh), /xoanhomtl để bỏ.
- /dangnoitl <tên> xem nguyên văn tin hôm nay, /tongkettl <tên> [24h|7d|homnay|homqua] tổng
  kết bằng AI như /tongket nhóm Zalo. Gõ được từ Telegram, Zalo và Zoom, chỉ chủ bot dùng được.
- Bot chỉ đọc: không gửi tin, không tham gia nhóm, không đánh dấu đã đọc. Cần cài đặt 1 lần
  (docs/telegram-nhom.md).

## 1.9.0 - 2026-12-03

- Bản tin AI (/tinai) có thêm phần "Cộng đồng đang bàn": tin AI được bàn nhiều nhất trên
  Hacker News 24 giờ qua, kèm số điểm và link thảo luận.
- Bản tin AI không còn lặp 1 bài báo 2-3 lần (Hugging Face, alphaXiv, arXiv): mỗi bài 1 lần,
  ghi "cũng có trên ...", bài nhiều nguồn cùng đưa được xếp lên đầu.
- Bản tin sáng: cùng 1 chuyện ở nhiều báo chỉ còn 1 tin, chuyện nhiều báo cùng đưa được ưu
  tiên; tin giống tin đã đưa hôm trước chỉ được chọn khi có diễn biến mới.
- Tra web khi chat: kết quả nhiều cách hỏi cùng tìm ra được ưu tiên; hỏi về 1 mã hay 1 sản
  phẩm cụ thể (FPT, iPhone, VN-Index...) thì bỏ kết quả lạc sang đối tượng khác.

## 1.8.0 - 2026-12-02

- /gia tra được giá ở 1 nơi bán: ghi tên cửa hàng ở đầu hoặc cuối câu, có dấu, không dấu,
  viết liền hay tên miền đều được (/gia samsung s26 fe dienmaycholon, /gia tgdd iphone 17,
  /gia tủ lạnh ở nguyễn kim).
- Thế Giới Di Động, Điện máy Xanh, CellphoneS, Hoàng Hà Mobile: em đọc thẳng trang cửa hàng
  đó (tối đa 5 món). Chợ Lớn, Nguyễn Kim, FPT Shop, Di Động Việt, Viettel Store, MediaMart,
  Phong Vũ: em tra web chỉ trong trang của cửa hàng đó.
- /khuyenmai: tên nơi bán đặt ở cuối câu cũng được, nhận cả tên viết liền và tên miền
  (/khuyenmai samsung dienmayxanh, /khuyenmai tủ lạnh ở chợ lớn).

## 1.7.2 - 2026-12-02

- /gia tra giá bằng code như khuyến mãi: đọc thẳng trang tìm kiếm Thế Giới Di Động, Điện máy
  Xanh, CellphoneS, Hoàng Hà Mobile, lấy giá niêm yết, giá cũ, % giảm từng máy; mỗi cửa hàng
  2 món rẻ nhất, bỏ máy cũ và phụ kiện trừ khi anh hỏi. Không cửa hàng nào có mới tra web + AI
  như trước.
- /khuyenmai: lọc gộp được nguồn + từ khoá (/khuyenmai dmx máy lạnh, /khuyenmai tttm voucher);
  từ khoá loại hàng (tủ lạnh, máy giặt) khớp cả khi tên món không ghi loại; trang web
  /khuyen-mai mỗi nơi bán 1 mục (bài + flash sale gộp chung).
- /help all và ví dụ trong /help có thêm /khuyenmai, /tinai, "tìm giá iPhone 17".

## 1.7.1 - 2026-12-01

- /khuyenmai hiện deal ở mức sản phẩm: tên máy, giá sau giảm, % giảm, giá cũ (vd "Samsung
  Galaxy A27 5G 8GB/128GB: 5.990.000đ (-29%, cũ 8.490.000đ)") từ flash sale Thế Giới Di
  Động, Điện máy Xanh và trang chiến dịch Điện Máy Chợ Lớn.
- Chương trình, voucher rút gọn còn vài dòng phía sau sản phẩm. Bản tin sáng, trang web
  /khuyen-mai và lọc từ khoá (vd /khuyenmai samsung) cũng hiện theo sản phẩm.
- Sửa tiêu đề chương trình bị lặp đôi ("Flash Sale... Flash Sale...") ở một số nguồn.

## 1.7.0 - 2026-12-01

- Khuyến mãi hot: /khuyenmai xem deal đang có ở Điện máy Xanh, Thế Giới Di Động, Điện Máy
  Chợ Lớn, Nguyễn Kim, CellphoneS, Hoàng Hà Mobile và các trung tâm thương mại TP.HCM
  (Vincom, Lotte Mart, Gigamall, Vạn Hạnh Mall).
- Lọc deal theo từ khoá (/khuyenmai máy lạnh), theo cửa hàng (/khuyenmai vincom) hoặc nhóm
  (/khuyenmai tttm); hỏi "có khuyến mãi gì hot không" cũng được.
- Bản tin khuyến mãi mỗi sáng: /khuyenmai on (hoặc /khuyenmai on 8 để chọn giờ), chỉ gửi
  deal mới so với hôm trước, không có gì mới thì không làm phiền; thành viên Zalo tự bật
  được. Tin đi qua bộ gom thông báo nên vẫn tôn trọng giờ yên lặng.
- Dữ liệu gom bằng code từ trang khuyến mãi chính thức của từng chuỗi, không tốn lượt AI;
  em tự gom lại vài lần trong ngày và báo anh khi một trang đổi cấu trúc hoặc chặn bot.
- Theo dõi từ khoá: /khuyenmai theo iphone 17 - có deal mới khớp là em báo ngay (giờ yên
  lặng thì để sáng). /bantin khuyenmai on để mục "Khuyến mãi mới" vào bản tin sáng.
- Trang web /khuyen-mai trên site xem được kho khuyến mãi, lọc theo nhóm, nơi bán, từ khoá.
- Bản tin AI 8h30 mỗi sáng tới Zalo + Zoom (như bản tin tin tức): tin chính từ AI News
  (Latent Space), bài báo đáng đọc trên Hugging Face Papers, arXiv, alphaXiv, phân tích và
  model mới của Artificial Analysis, số The Batch trong tuần.
- /tinai đọc bản tin AI ngay tại kênh đang chat, /tinai gui phát ngay tới Zalo + Zoom.
  LMArena chặn bot nên chưa có trong bản tin.

## 1.6.0 - 2026-11-27

- Zalo → Facebook: bài xem trước, /fb_nhom, /fb_boloc, /fb_loclai hiện tên nhóm Zalo thay cho
  dãy số ID.
- Lọc trùng so chung mọi nhóm nguồn: một deal chia sẻ ở nhiều nhóm chỉ vào hàng chờ 1 lần,
  nhận ra cả bài đăng lại thêm/bớt vài dòng, người bán đăng lại ảnh cũ cùng giá, ảnh bị nén
  lại. Cùng mẫu nhưng khác giá vẫn là deal mới.
- /fb_xem cho biết bài bị đăng lại mấy lần, ở nhóm nào; /fb_boloc thống kê theo từng nhóm;
  /fb_loclai bỏ luôn bài trùng giữa các nhóm đang nằm trong hàng chờ.
- Bỏ bài hỏi xin link, tuyển CTV, vay tiền... khi bài không có giá và không có link Shopee
  (tắt bằng FACEBOOK_SKIP_NON_SALE_POSTS=0).
- Zalo: câu trả lời quá lâu (gateway đã báo lỗi) vẫn được gửi bù khi xong; tin nhắc, tổng
  kết, thông báo tới gần như tức thì.
- Zalo: Python bận hoặc vừa khởi động lại thì tin chữ/ảnh/thoại tự gửi lại thay vì báo lỗi
  ngay; khi deploy, tin dài gửi dở không bị gửi lặp từ đầu, bài Facebook đang gom được gửi nốt.
- Zalo: chưa khôi phục được phiên lúc khởi động thì báo anh và tự thử lại; phiên bị Zalo từ
  chối thì báo ngay để /zalo quét QR.
- /phantich nhanh hơn: phe lạc quan và thận trọng tranh luận trong 1 lượt, bớt 2 lượt AI và
  các khoảng chờ 3 giây; hỏi lại cùng mã trong 15 phút chỉ viết lại phần diễn giải.
- "So sánh A B C": lấy dữ liệu các mã cùng lúc, 2 mã đầu có tranh luận đầy đủ.
- Mã UPCOM/HNX: phiên trần/sàn hợp lệ không còn bị coi là giá chưa điều chỉnh; ngưỡng sát
  trần/gần sàn theo biên độ từng sàn. Bỏ dòng "xác suất model thống kê".
- Nhắc việc gửi đúng giờ hẹn; vòng gửi nhắc tự chạy lại khi gặp lỗi bất ngờ và báo anh.
- Lượt chat của anh không còn phải chờ khi có việc nền /viec và thành viên Zalo cùng chat.
- Khi 9Router lỗi, Groq trả lời được nhiều lượt hơn; câu trả lời không còn bị cụt im lặng khi
  nhà cung cấp lỗi giữa chừng; /agent tổng hợp từ dữ liệu đã tra thay vì báo quá bước.
- /gia và tra web không còn số trích dẫn kiểu [1]; giọng chat ít lẫn chữ Trung/Nhật/Hàn.
- Web nhẹ hơn: trang và CSS được nén (trang lễ hội 120 KB còn 26 KB), trang không đổi xem lại
  gần như không tốn dữ liệu, phông chữ không làm chậm lúc mở.
- Trang quản trị tự làm mới 1 lần/60 giây bằng 1 request; khoá phiên mới nên cần đăng nhập
  lại 1 lần; chặn thao tác gửi từ trang web khác.
- Zoom: câu trả lời tới 4.096 ký tự gửi 1 tin. App màn hình chỉ dùng HTTPS, dữ liệu không đổi
  thì không tải lại.
- Bot khởi động nhanh, nhẹ hơn (biên dịch sẵn, gỡ thư viện không dùng); log không ghi nội dung
  tin thoại, khoá bí mật lỡ lọt vào chi tiết lỗi cũng được che.
- DB: bot không còn treo khi DB đang chạy lệnh dài; mỗi lệnh 1 vòng mạng thay vì 2, ít truy
  vấn khi rảnh; Zalo không còn lỗi lệnh đầu tiên sau khi Supabase cắt kết nối rảnh. /status có
  thêm dòng pool kết nối DB.

## 1.5.0 - 2026-11-25

- Tín hiệu cổ phiếu từ nhóm Zalo: em đọc các nhóm chứng khoán đang theo dõi, thấy ai gợi ý
  mua/bán mã nào (kể cả tự báo đã mua, đã bán, chốt lời, cắt lỗ) thì báo về Zoom và Zalo
  sau khoảng 2-3 phút, kèm tên người nói, nhóm, giờ, vùng giá và câu nguyên văn.
- Mặc định chỉ theo dõi trưởng nhóm và phó nhóm. Bật bằng `/tinhieu on <nhóm>`, nhận mọi
  thành viên thì thêm `tatca`, theo dõi thêm một người không phải admin bằng
  `/tinhieu nguoi <nhóm> <tên>`.
- `/tinhieu HPG` xem ai đã nói về HPG, ở nhóm nào; `/tinhieu top` xem mã được nhiều người
  nói nhất; `/tinhieu nhip 30` đổi sang quét 30 phút một lần.
- Tin báo có dòng "🔥" khi nhiều người cùng nói một mã trong ngày và "⭐" khi mã đang có
  trong danh mục. Đây là ý kiến thành viên nhóm, không phải khuyến nghị của em.
- Tổng kết nhóm và `/dangnoi` hiểu được tin trả lời: câu "mã này múc được" giờ kèm tin được
  trả lời. Chú thích của ảnh trong nhóm cũng được lưu.
- Nhóm Facebook đăng dồn ảnh không còn làm mất tin chữ của nhóm chứng khoán.
- Thêm nhóm từ Telegram hoặc Zoom có hiệu lực ngay, không phải chờ tới 1 phút.

## 1.4.1 - 2026-11-24

- Tra được mã CEO (C.E.O Group, sàn HNX): "CEO", "giá CEO", "phân tích CEO", "CEO hôm nay
  sao rồi"... trước đây em hiểu nhầm là chữ "CEO" (giám đốc) nên báo chưa tra ra mã.
  Câu kiểu "CEO của công ty X là ai" thì vẫn hiểu là chức danh.
- Tra được mã có chữ số, có nhiều ở sàn HNX: L14, VC3, S99, C69, PC1, HT1...
- Mã sàn HNX/UPCOM hết cảnh lúc tra được lúc không: em kiểm tra mã theo danh sách niêm yết
  của cả ba sàn, không còn phụ thuộc một lần lấy giá có thể lỗi rồi bị nhớ 10 phút.
- "tra mã CEO", "tra HPG" không còn kéo theo giá mã TRA (Traphaco); hỏi "giá TRA" vẫn ra mã này.

## 1.4.0 - 2026-11-23

- Bát Tự mới: `/battu 15/3/1990 9h30 nam` lập tứ trụ theo tiết khí tới phút, tàng can,
  thập thần, đại vận và tiểu vận năm nay (không tốn AI); `/battu_chitiet` để AI luận giải.
- Thước Lỗ Ban: `/loban 80 cửa` cho biết số đo rơi vào cung tốt hay xấu trên thước thông thủy,
  dương trạch, âm phần và các số đo tốt gần nhất.
- Cung phi Bát Trạch: `/cungphi 1990 nữ` cho cung mệnh, nhóm Đông/Tây tứ mệnh và 4 hướng tốt,
  4 hướng xấu.
- Tử vi có thêm vận năm: lưu niên, tiểu hạn, đại hạn, lưu Tứ Hóa và sao lưu; thêm "năm 2027"
  ở cuối lệnh `/tuvi` để xem năm khác. AI luận giải vận năm dựa đúng các số này.
- Lá số rơi vào chỗ các sách tính khác nhau (sinh 23h-24h, sinh tháng nhuận, tuổi Canh, sinh
  trước 1968) có dòng lưu ý riêng để anh biết vì sao có thể khác app khác.
- Thần số học thêm số ngày cá nhân và số nợ nghiệp (sinh ngày 13, 14, 16, 19).
- `/lich` biết 206 lễ hội Việt Nam: hỏi "hội Lim", "lễ hội tháng Giêng ở Bắc Ninh", "tháng này
  có lễ hội gì", "còn mấy ngày tới hội Lim"; xem một ngày cũng hiện lễ hội của ngày đó.
- Trang web có thêm `/lich/le-hoi`: lễ hội cả năm, lọc theo tỉnh.
- Sửa lịch âm ngày 07/05/2054 và 09/04/2062 bị ghi "ngày 0" (đúng là ngày 30 tháng 3 và
  ngày 30 tháng 2); tiết khí của từng ngày giờ tính chính xác hơn (vài ngày giao tiết trước
  đây ghi sai tên tiết, vd 23/10/2019).
- Tra ngày trước 1968 có lưu ý: lịch âm thời đó tính theo múi giờ khác nên có ngày lệch 1
  ngày so với cách tính hiện nay.
- Trang thần số học sửa dòng giải thích tuổi đỉnh cao cho số chủ đạo 22, 33.

## 1.3.0 - 2026-11-18

- Lệnh `/nhomzalo` gõ được từ Telegram, Zoom và Zalo: liệt kê mọi nhóm Zalo bot đang ở
  kèm tên, số thành viên và group ID; nhóm đang theo dõi có ✅, nguồn Facebook có 📣.
- Lọc nhóm theo tên, không cần gõ dấu: `/nhomzalo gia dinh`.
- Thêm nhóm không cần chép group ID: xem `/nhomzalo` rồi gõ `/themnhom 3` (hoặc
  `/fb_themnhom 3`); bỏ trống tên gợi nhớ thì em tự đặt theo tên nhóm.

## 1.2.0 - 2026-11-16

- Bản tin sáng không còn lẫn tin cũ: bỏ tin đăng quá 36 giờ, và không lặp lại tin đã
  có trong bản tin 2 ngày trước.
- Cùng một bài xuất hiện ở hai nguồn chỉ còn 1 lần trong danh sách "đọc bài N".
- Em chọn tin kỹ hơn: bỏ tin đồn, bài PR, khuyến nghị mua bán cổ phiếu, nhận định không
  có số liệu; tin kinh tế tối đa 4/8 tin để còn chỗ cho thời sự và công nghệ.
- Một nguồn RSS lỗi 3 ngày liền (hoặc cả tuần không có tin mới) thì em nhắn báo anh 1
  lần để đổi link. Nguồn chỉ tạm im dịp cuối tuần, Tết thì không báo.
- Phân tích cổ phiếu thôi dùng thư viện vnstock: bản cũ bị nhà phát triển khoá từ 10/11,
  làm mất một phần dữ liệu và chặn cập nhật bot.
- Sàn niêm yết (để làm tròn đúng bước giá), khối ngoại phiên gần nhất và lịch cổ tức,
  đại hội cổ đông giờ lấy thẳng từ VCI. Bỏ mục tin công ty của VCI; tin về mã vẫn lấy
  từ báo.

## 1.1.0 - 2026-10-31

- App Android "Lan Anh Màn hình" cho điện thoại cũ: giờ, lịch âm dương, thời tiết,
  danh sách cổ phiếu theo dõi, giá vàng, giá xăng, tỷ giá và tin tức, tự cập nhật 5 phút.
  Giờ đêm màn hình tự tắt, đưa tay lại gần là sáng lại.
- Lệnh `/app moi <tên>` lấy mã ghép app (hết hạn sau 10 phút), `/app` xem các máy đã
  ghép, `/app xoa <số>` thu hồi máy.

## 1.0.0 - 2026-10-30

- Câu chuyện đời thường không còn bị kéo sang cổ phiếu: phần "broker chứng khoán" của
  Lan Anh chỉ dùng khi anh hỏi cổ phiếu, đầu tư, vàng, ngoại tệ hay crypto.
- Câu trò chuyện thường gửi AI ngắn hơn khoảng 1/3, đỡ bị giới hạn lượt của nhà cung
  cấp AI miễn phí.
- Bot có số phiên bản và lịch sử cập nhật: xem bằng `/phienban`, `/status` có dòng
  phiên bản.
- Sau mỗi lần deploy bản mới, em nhắn báo anh qua Telegram và Zoom (trong giờ yên lặng
  thì để sáng báo).

## 0.8.0 - 2026-10-30

- Trang `/admin/avatar`: Lan Anh qua ảnh chân dung sống, có giọng nói và rảnh tay.
- Giọng đọc Hoài My (Microsoft Edge), lỗi thì đọc lại bằng Gemini.
- Chữ hiện ngay và chạy dần trong lúc soạn, khẩu hình và chớp mắt tự nhiên hơn.

## 0.7.0 - 2026-10-29

- Hỏi tự nhiên được trả lời bằng code nhiều hơn, sửa ghi nhầm khoản chi.
- Ảnh: ưu tiên provider đọc được ảnh, ghi rõ model nào đã đọc; prompt tạo ảnh dễ chép.
- Bản tin tóm tắt theo nội dung bài, chặn số liệu và chức danh bịa.
- Web LCTA: trang riêng từng ngày lễ, ngày tốt theo tháng, tuổi theo năm sinh, lịch
  vạn niên; gộp URL trùng, chặn bot huấn luyện AI.

## 0.6.0 - 2026-10-27

- Hỏi tự nhiên thay cho lệnh: không cần nhớ ~100 lệnh.
- Xổ số theo tỉnh, giá vàng, giá xăng (cả trên web), Gemini Live làm dự phòng cuối.
- Sửa sau chạy thật: RAM, tin thoại, Zoom, hỏi giá sản phẩm; cài ffmpeg cho `/noi`.
- Web: diễn giải tử vi và Kỳ Môn bằng lời thường, thiết kế lại giao diện, SEO, xác minh
  Google Search Console.

## 0.5.0 - 2026-10-25

- Nâng cấp lớn: tra web bằng chính provider khi tắt Tavily, Kỳ Môn Độn Giáp, trí nhớ
  dài hạn mới, nhắc việc, tin thoại/ảnh/tài liệu, công cụ vận hành.
- Web: dải giờ hoàng đạo gọn trên điện thoại, lá số giữ bàn 4x4.

## 0.4.0 - 2026-10-23

- Web và trang quản trị thiết kế lại giao diện; admin chia tab, web có tab thời tiết.
- Tử vi, thần số học chuẩn hơn; giao diện theo mệnh Đại Lâm Mộc.
- Đăng nhập web cho AI, sửa địa điểm thời tiết, sửa lỗi 503 khi nhiều người vào.

## 0.3.0 - 2026-10-21

- Thời tiết (mặc định TP.HCM), âm lịch và đọc nguyên bài báo trong chat, không tốn AI.
- `/lich` tra tự do, `/tsh` thần số học, `/tuvi` lá số; web lịch, tử vi, thần số học.

## 0.2.0 - 2026-10-17

- Zalo: `/tongket on|off` bật/tắt tổng kết hằng ngày theo nhóm.
- Trang admin cuộn được và bấm tab đúng trên điện thoại.
- Sửa deploy: chạy lại root trong supervisord.

## 0.1.0 - 2026-10-11

- Rà soát và nâng cấp toàn diện: sửa lỗi, bảo mật, độ bền, AI, phân tích cổ phiếu,
  trang quản trị web.
