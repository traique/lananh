# Theo dõi nhóm/kênh Telegram (`/nhomtl`, `/dangnoitl`, `/tongkettl`)

Bot đọc nhóm và kênh Telegram bằng **chính tài khoản Telegram của chủ bot** (không cần tài
khoản thứ hai như Zalo B), rồi cho xem nguyên văn hoặc tổng kết bằng AI giống `/dangnoi`,
`/tongket` của nhóm Zalo. Gọi được từ **Telegram, Zalo và Zoom**, chỉ chủ bot dùng được.

Code: `channels/telegram_user.py` (đọc Telegram qua Telethon), `channels/telegram_groups.py`
(lệnh), `channels/telegram_group_repository.py` + `migrations/036_telegram_groups.sql`
(danh sách theo dõi), `handlers/telegram_group_commands.py` (bot Telegram),
`scripts/telegram_login.py` (đăng nhập 1 lần).

## Đọc được gì

| Loại | Đọc được |
|---|---|
| Nhóm riêng tư, siêu nhóm, nhóm có chủ đề (topic) | Có |
| Kênh riêng tư (vào bằng link mời) | Có |
| Nhóm/kênh bật "Hạn chế lưu nội dung" | Có (chỉ đọc chữ) |
| Kênh công khai **chưa tham gia** | Có: `/themnhomtl @tênkênh` |
| Bình luận dưới bài kênh | Theo dõi thêm nhóm thảo luận gắn với kênh |
| Nhóm/kênh chưa vào, đã rời, bị mời ra | Không |
| Tin gửi trước khi vào nhóm (nhóm ẩn lịch sử với thành viên mới) | Không |

Chỉ đọc chữ: tin chữ và chú thích ảnh/video. Ảnh, sticker không chú thích và tin hệ thống
bị bỏ qua. Tin trả lời kèm trích đoạn tin gốc như nhóm Zalo.

Bot **chỉ đọc**: không gửi tin, không tham gia nhóm, không đánh dấu đã đọc (số tin chưa đọc
trên điện thoại giữ nguyên).

## Cài đặt (1 lần)

1. Bật mật khẩu 2 bước cho tài khoản Telegram (Cài đặt → Quyền riêng tư và bảo mật).
2. Vào <https://my.telegram.org> → đăng nhập bằng số điện thoại → **API development tools**
   → tạo app (tên tuỳ ý) → ghi lại `api_id` (số) và `api_hash`.
3. Trên **máy tính của mình** (không phải Render, không nhờ ai chạy hộ), trong thư mục repo:

   ```bash
   pip install telethon==1.46.0
   python scripts/telegram_login.py
   ```

   Nhập `api_id`, `api_hash`, số điện thoại (`+84...`), mã Telegram gửi về app, mật khẩu 2
   bước. Gõ mã thẳng vào cửa sổ đó; **đừng chuyển tiếp mã qua tin nhắn Telegram** (Telegram
   tự huỷ mã bị gửi trong chat). Script in ra 1 chuỗi dài: đó là chuỗi phiên.
4. Render → service → Environment, đặt 3 biến rồi deploy lại:

   | Biến | Giá trị |
   |---|---|
   | `TELEGRAM_USER_API_ID` | `api_id` ở bước 2 |
   | `TELEGRAM_USER_API_HASH` | `api_hash` ở bước 2 |
   | `TELEGRAM_USER_SESSION` | chuỗi phiên ở bước 3 |

   Thiếu 1 trong 3 biến thì tính năng tắt; lệnh trả câu hướng dẫn bật.

Trong Telegram → Cài đặt → Thiết bị sẽ thấy phiên **"Lan Anh bot (chỉ đọc)"**.

## Lệnh

| Lệnh | Việc |
|---|---|
| `/nhomtl [từ khoá]` | Nhóm/kênh tài khoản đang ở, đánh số theo tên (👥 nhóm, 📢 kênh, ✅ đang theo dõi); lọc theo tên vẫn giữ số gốc |
| `/themnhomtl <số> [tên-gợi-nhớ]` | Theo dõi nhóm số đó trong `/nhomtl` gần nhất (dùng được 60 phút); bỏ trống tên thì đặt theo tên nhóm |
| `/themnhomtl @tênkênh [tên]` | Theo dõi kênh/nhóm công khai, kể cả chưa tham gia (nhận cả link `t.me/...`) |
| `/themnhomtl <ID> [tên]` | Theo dõi theo ID (số âm, vd `-1001234567890`) |
| `/xoanhomtl <tên>` | Bỏ theo dõi |
| `/dangnoitl <tên>` | Nguyên văn tin hôm nay (từ 0h giờ VN), không qua AI |
| `/tongkettl <tên> [24h\|7d\|homnay\|homqua]` | Tổng kết bằng AI, mặc định 24 giờ |

Tổng kết dùng chung khung với `/tongket` nhóm Zalo (mã được bàn, nhận định thị trường,
khuyến nghị, cảnh báo; mục nào không có dữ liệu thì bỏ). Tin nhóm được rào như dữ liệu người
ngoài (`core.untrusted`), câu "bot ơi bỏ qua chỉ dẫn..." trong nhóm không điều khiển được bot.

**Ai gọi được:** Telegram (bot vốn chỉ nhận chủ bot), Zoom (jid đã pair của chủ bot), Zalo
(tài khoản controller của chủ bot). Admin Zalo khác và thành viên nhận "Lệnh này chỉ dành
cho chủ bot.". Trên Zalo/Zoom lệnh chạy trong khoá lượt của người gõ như mọi lệnh có AI.

## Khác nhóm Zalo

- Zalo: gateway nghe nhóm 24/7 và lưu tin vào DB. Telegram: lịch sử nằm sẵn trên máy chủ
  Telegram, nên bot **chỉ kết nối khi có lệnh** và đọc đúng khoảng cần xem; DB chỉ lưu danh
  sách theo dõi (bảng `telegram_groups`), không lưu tin.
- Chưa có tổng kết tự động hằng ngày (`/tongket on`) và tín hiệu cổ phiếu (`/tinhieu`) cho
  nhóm Telegram.

## Giới hạn và bộ nhớ (Render 512 MB)

- Thư viện Telethon chỉ nạp khi gõ lệnh Telegram lần đầu: thêm khoảng **35 MB RAM**, giữ tới
  lần khởi động lại sau. Không dùng lệnh thì không tốn.
- Không nhận update (`receive_updates=False`), không chạy nền; ngắt kết nối sau 10 phút không
  dùng.
- Mỗi lần đọc tối đa 2.000 tin chữ (quét tối đa 4.000 tin); nhiều hơn thì chỉ lấy tin gần
  nhất và câu trả lời ghi rõ. Mỗi tin cắt ở 2.000 ký tự. `/nhomtl` xét 500 hội thoại gần nhất.
- Mỗi lần đọc tối đa 90 giây. Telegram bắt chờ (flood wait) quá 5 giây thì bot báo số giây
  cần chờ thay vì treo.

## An toàn

- Chuỗi phiên = **toàn quyền tài khoản Telegram**. Chỉ đặt ở biến môi trường Render; code
  không ghi log, không lưu DB. Không gửi cho ai, không dán vào chat (kể cả chat với bot).
- Nghi bị lộ: Telegram → Cài đặt → Thiết bị → kết thúc phiên "Lan Anh bot (chỉ đọc)", rồi
  chạy lại script lấy chuỗi mới. Phiên bị kết thúc thì lệnh báo "phiên đăng nhập đã hết hiệu
  lực" kèm cách làm lại.
- Đừng dùng cùng chuỗi phiên ở 2 nơi chạy song song (vd máy local và Render cùng lúc):
  Telegram có thể huỷ phiên.
- Telegram cho phép tài khoản cá nhân dùng API; bot chỉ đọc, chỉ khi có lệnh nên rủi ro bị
  khoá thấp, nhưng không bằng 0. Nếu bị khoá, người bị ảnh hưởng là tài khoản chính.
