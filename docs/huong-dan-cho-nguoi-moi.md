# Hướng dẫn cho người mới: tự dựng trợ lý Lan Anh từ con số 0

Dành cho người **chưa có tài khoản gì và chưa từng lập trình**. Làm lần lượt từ trên
xuống, mỗi bước chỉ cần trình duyệt (Chrome/Edge) và điện thoại. Không cần cài phần mềm,
không cần biết code.

- **Thời gian:** khoảng 1-2 giờ cho lần đầu.
- **Chi phí:** 0 đồng. Mọi dịch vụ bên dưới đều dùng gói miễn phí.
- **Cần chuẩn bị:** 1 máy tính có Chrome, 1 điện thoại cài Telegram, 1 địa chỉ Gmail.

Bản trang web có nút bấm mở thẳng trang đăng ký, nút tạo khoá ngay trên trang và thanh
tiến độ: [huong-dan-cho-nguoi-moi.html](huong-dan-cho-nguoi-moi.html) (tải file về, mở bằng
trình duyệt).

Làm xong bạn có một trợ lý AI tên Lan Anh chạy 24/7, nhắn tin qua Telegram: trò chuyện,
nhớ thông tin về bạn, nhắc việc, ghi chi tiêu, bản tin sáng, tra giá vàng/tỷ giá, phân
tích cổ phiếu... Muốn nhắn qua Zalo thì làm thêm phần [Zalo](#phần-thêm-a-dùng-bot-qua-zalo)
ở cuối.

---

## Bot gồm những phần nào?

Bot được ghép từ vài dịch vụ miễn phí, mỗi dịch vụ lo một việc:

| Dịch vụ | Ví von | Làm gì cho bot |
|---|---|---|
| **Telegram** | Điện thoại | Nơi bạn nhắn tin với bot |
| **Google AI Studio** (+ Groq, OpenRouter) | Bộ não | AI đọc tin và soạn câu trả lời |
| **Supabase** | Cuốn sổ | Lưu trí nhớ, lịch sử, nhắc việc, chi tiêu |
| **GitHub** | Kho chứa | Giữ bản sao mã nguồn của riêng bạn |
| **Render** | Ngôi nhà | Máy chủ chạy bot suốt ngày đêm |
| **UptimeRobot** | Đồng hồ báo thức | Gọi Render 5 phút một lần để máy chủ không "ngủ" |

---

## Danh sách tài khoản cần tạo

| # | Tài khoản | Bắt buộc? | Bạn sẽ lấy được |
|---|---|---|---|
| 1 | Gmail | ✅ Bắt buộc | Email dùng để đăng ký mọi thứ bên dưới |
| 2 | Telegram | ✅ Bắt buộc | Token của bot + ID Telegram của bạn |
| 3 | GitHub | ✅ Bắt buộc | Bản sao mã nguồn của riêng bạn |
| 4 | Supabase | ✅ Bắt buộc | Chuỗi kết nối cơ sở dữ liệu |
| 5 | Google AI Studio | ✅ Bắt buộc | API key Gemini (bộ não chính) |
| 6 | Render | ✅ Bắt buộc | Máy chủ chạy bot + địa chỉ web của bot |
| 7 | UptimeRobot | ⭐ Rất nên có | Giữ bot luôn thức, trả lời nhanh |
| 8 | Groq | ⭐ Nên có | AI dự phòng + chép lời tin nhắn thoại nhanh |
| 9 | OpenRouter | Nên có | AI dự phòng thêm |
| 10 | Tavily | Nên có | Tra cứu web (tin tức, thông tin mới) |

Mục 1-6 là đủ để bot chạy. Mục 7-10 giúp bot ổn định và giỏi hơn, cũng miễn phí, chỉ
mất thêm vài phút.

---

## Bước 0: Mở "sổ ghi chép"

Trong lúc làm bạn sẽ nhận được nhiều mã dài. Mở **Notepad** (Windows) hoặc **Ghi chú**
(Mac/điện thoại), dán mẫu dưới đây vào, xong bước nào thì điền giá trị bước đó vào sau
dấu `=`:

```text
TELEGRAM_TOKEN=
ALLOWED_USER_ID=
DATABASE_URL=
GOOGLE_AI_STUDIO_API_KEY_1=
SETTINGS_ENC_KEY=
ADMIN_USER=
ADMIN_PASS=
GROQ_API_KEY=
OPENROUTER_API_KEY=
TAVILY_API_KEY=
```

> ⚠️ **Các mã này giống chìa khoá nhà.** Không gửi cho ai, không chụp màn hình đăng
> lên mạng, không dán vào file nào trên GitHub. Cất sổ ở nơi an toàn: bạn sẽ cần lại khi
> sửa cấu hình.

---

## Bước 1: Gmail

Đã có Gmail thì bỏ qua bước này.

1. Vào <https://accounts.google.com/signup>.
2. Điền họ tên, ngày sinh, chọn địa chỉ Gmail, đặt mật khẩu, xác minh số điện thoại.

Nên dùng **cùng một Gmail** cho mọi bước sau. Hầu hết dịch vụ có nút "Continue with
Google" (đăng nhập bằng Google), bấm là xong, không phải nhớ thêm mật khẩu.

---

## Bước 2: Telegram, tạo bot và lấy ID của bạn

### 2.1. Cài Telegram

Tải app **Telegram** trên CH Play / App Store, đăng ký bằng số điện thoại.

### 2.2. Tạo bot với BotFather

1. Trong Telegram, bấm ô tìm kiếm, gõ `@BotFather` và chọn tài khoản có **dấu tích
   xanh** (cẩn thận tài khoản giả).
2. Bấm **Start** (hoặc gõ `/start`).
3. Gõ `/newbot` rồi gửi.
4. BotFather hỏi **tên hiển thị**: gõ tên tuỳ ý, ví dụ `Lan Anh`.
5. BotFather hỏi **username**: phải viết liền, không dấu và **kết thúc bằng `bot`**, ví
   dụ `lananh_cuatoi_bot`. Bị báo trùng thì thử tên khác.
6. BotFather trả về một tin có đoạn mã dạng:

   ```text
   1234567890:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw
   ```

   Đây là **token của bot**. Chép vào sổ: `TELEGRAM_TOKEN=1234567890:AAH...`

### 2.3. Lấy ID Telegram của bạn

Bot chỉ trả lời đúng một người là bạn, nhận ra bạn qua **ID** (một dãy số, khác với
@username).

1. Tìm `@userinfobot` trong Telegram, bấm **Start**.
2. Bot trả về dòng `Id: 123456789`.
3. Chép **dãy số** vào sổ: `ALLOWED_USER_ID=123456789`

---

## Bước 3: GitHub, tạo bản sao mã nguồn của bạn

### 3.1. Tạo tài khoản

1. Vào <https://github.com/signup>.
2. Nhập Gmail, đặt mật khẩu, chọn username, giải câu đố xác minh, nhập mã gửi về email.
3. Chọn gói **Free** nếu được hỏi.

### 3.2. Fork (sao chép) repo về tài khoản của bạn

1. Đăng nhập GitHub, mở <https://github.com/traique/lananh>.
2. Bấm nút **Fork** ở góc trên bên phải, rồi bấm **Create fork**.
3. Bạn có bản sao tại `https://github.com/<username-của-bạn>/lananh`.

### 3.3. Bật GitHub Actions (kiểm tra tự động)

Render chỉ cập nhật bot khi GitHub kiểm tra code xong và báo đạt. Trên bản fork, phần
kiểm tra này mặc định đang tắt:

1. Trong repo fork của bạn, bấm tab **Actions**.
2. Bấm nút xanh **I understand my workflows, go ahead and enable them**.

### 3.4. Tắt Zalo và Zoom cho lần chạy đầu (quan trọng)

File cấu hình mặc định đang **bật Zoom**. Chưa có tài khoản Zoom mà để nguyên thì bot báo
thiếu cấu hình và **không khởi động được**. Zalo cũng nên tắt ở lần đầu, chạy ổn rồi mới
bật.

1. Trong repo fork, bấm vào file **`render.yaml`**.
2. Bấm biểu tượng **cây bút ✏️** (Edit this file) ở góc phải phía trên nội dung file.
3. Bấm vào vùng chữ, nhấn **Ctrl + F** (Mac: **Cmd + F**), tìm `ZALO_ENABLED`. Dòng
   ngay bên dưới là:

   ```yaml
           value: "true"
   ```

   Chỉ đổi chữ `true` thành `false`, **giữ nguyên dấu ngoặc kép và khoảng trắng đầu
   dòng**:

   ```yaml
           value: "false"
   ```

4. Tìm tiếp `ZOOM_ENABLED` và đổi `"true"` ở dòng ngay dưới thành `"false"` y như trên.
5. Bấm nút xanh **Commit changes...**, rồi bấm **Commit changes** lần nữa trong hộp
   thoại.

> Tab **Actions** sẽ chạy kiểm tra cho thay đổi này, mất khoảng 10 phút. Không cần
> chờ, cứ làm tiếp các bước sau.

---

## Bước 4: Supabase, tạo cơ sở dữ liệu

### 4.1. Tạo tài khoản và dự án

1. Vào <https://supabase.com>, bấm **Start your project**, chọn **Continue with GitHub**
   (dùng luôn tài khoản GitHub vừa tạo).
2. Nếu được hỏi tạo **Organization**: đặt tên tuỳ ý, chọn gói **Free**.
3. Bấm **New project** và điền:
   - **Project name:** `lananh`
   - **Database Password:** tự đặt mật khẩu **chỉ gồm chữ và số**, dài từ 16 ký tự. Đừng
     dùng nút **Generate a password**: mật khẩu tạo ra có thể chứa ký tự đặc biệt (như
     `@ # % / ? &`), làm hỏng chuỗi kết nối. Bản trang web của hướng dẫn có nút tạo sẵn
     mật khẩu chữ và số. **Chép mật khẩu vào sổ ngay**: lát nữa cần dùng và Supabase
     không hiện lại.
   - **Region:** chọn **Southeast Asia (Singapore)** (gần máy chủ Render nhất).
4. Bấm **Create new project**, chờ 1-2 phút.

### 4.2. Lấy chuỗi kết nối (DATABASE_URL)

1. Trong dự án, bấm nút **Connect** trên thanh trên cùng. Không thấy nút này thì vào
   **Project Settings → Database**.
2. Ở mục **Connection string**, chọn dạng **URI** và chọn **Session pooler**.
   Không chọn "Direct connection", vì Render không kết nối được kiểu đó.
3. Copy chuỗi, có dạng:

   ```text
   postgresql://postgres.abcdefghijkl:[YOUR-PASSWORD]@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres
   ```

4. Thay cả cụm `[YOUR-PASSWORD]` (**cả hai dấu ngoặc vuông**) bằng mật khẩu ở bước 4.1.
   Ví dụ mật khẩu là `Abc123xyz` thì thành:

   ```text
   postgresql://postgres.abcdefghijkl:Abc123xyz@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres
   ```

5. Chép vào sổ: `DATABASE_URL=postgresql://...`

✅ Chuỗi đúng thì có chữ `pooler.supabase.com`, kết thúc bằng `:5432/postgres`, và không
còn dấu `[` `]`.

Không cần tạo bảng nào: bot tự tạo bảng ở lần chạy đầu.

---

## Bước 5: Google AI Studio, lấy "bộ não" Gemini

1. Vào <https://aistudio.google.com>, đăng nhập bằng Gmail, đồng ý điều khoản.
2. Bấm **Get API key** (menu bên trái hoặc góc trên).
3. Bấm **Create API key** (nếu được hỏi chọn project, cứ chọn project gợi ý hoặc tạo mới).
4. Copy key, bắt đầu bằng `AIza...`.
5. Chép vào sổ: `GOOGLE_AI_STUDIO_API_KEY_1=AIza...`

Gói miễn phí giới hạn số lượt mỗi ngày nhưng đủ cho một người dùng. Bot tự chuyển sang AI
dự phòng (bước 6) khi hết lượt.

---

## Bước 6 (nên làm): AI dự phòng và tra cứu web

Ba dịch vụ dưới đây đều miễn phí, mỗi cái 2-3 phút. Có đủ thì khi một AI hết lượt hoặc
lỗi, bot vẫn trả lời được.

### 6.1. Groq: AI dự phòng và chép lời tin thoại

Groq chép lời tin nhắn thoại nhanh. Không có Groq bot vẫn nghe được tin thoại bằng Gemini,
nhưng tốn thêm lượt Gemini.

1. Vào <https://console.groq.com>, đăng nhập bằng Google.
2. Vào mục **API Keys**, bấm **Create API Key**, đặt tên `lananh`.
3. Copy key (bắt đầu bằng `gsk_...`). **Key chỉ hiện một lần**: copy ngay.
4. Chép vào sổ: `GROQ_API_KEY=gsk_...`

### 6.2. OpenRouter: AI dự phòng thêm

1. Vào <https://openrouter.ai>, bấm **Sign in**, đăng nhập bằng Google.
2. Vào **Keys** (trong menu tài khoản), bấm **Create Key**, đặt tên `lananh`.
3. Copy key (bắt đầu bằng `sk-or-...`), chỉ hiện một lần.
4. Chép vào sổ: `OPENROUTER_API_KEY=sk-or-...`

Không cần nạp tiền: bot dùng các model miễn phí (khoảng 50 lượt/ngày).

### 6.3. Tavily: tra cứu web

1. Vào <https://app.tavily.com>, đăng nhập bằng Google.
2. Trang chính hiện sẵn API key (bắt đầu bằng `tvly-...`), bấm copy.
3. Chép vào sổ: `TAVILY_API_KEY=tvly-...`

Gói miễn phí có 1000 lượt tra mỗi tháng.

---

## Bước 7: Tự tạo khoá mã hoá và mật khẩu trang quản trị

### 7.1. Khoá mã hoá SETTINGS_ENC_KEY

Bot dùng khoá này để mã hoá thông tin nhạy cảm trước khi lưu vào Supabase. Khoá phải đúng
định dạng: **44 ký tự, kết thúc bằng dấu `=`**. Tạo ngay trong trình duyệt:

1. Mở Chrome, mở một tab mới bất kỳ.
2. Nhấn **F12** (Mac: **Cmd + Option + J**), chọn tab **Console**.
3. Dán dòng sau vào, nhấn **Enter**:

   ```js
   btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32)))).replace(/\+/g,'-').replace(/\//g,'_')
   ```

   Nếu Chrome chặn dán và yêu cầu gõ `allow pasting`: gõ đúng chữ `allow pasting`, nhấn
   Enter, rồi dán lại.

4. Console in ra một dòng dạng `'OXjpGdYfTY7_Uq8UJS8Kyv74AaLH8TST6qir1HdyF2k='`.
   Copy phần **bên trong dấu nháy đơn** (không lấy dấu `'`).
5. Chép vào sổ: `SETTINGS_ENC_KEY=OXjpGd...=`

> ⚠️ **Không được làm mất hay đổi khoá này** sau khi bot đã chạy. Mất khoá thì phiên đăng
> nhập Zalo và các cài đặt bí mật đã lưu không đọc lại được nữa.

(Biết dùng Python thì có thể tạo bằng
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.)

### 7.2. Tài khoản trang quản trị /admin

Bot có trang web quản trị (xem provider, lượt dùng, RAM...). Bạn tự đặt:

- `ADMIN_USER`: tên đăng nhập tuỳ ý, ví dụ `chubot`.
- `ADMIN_PASS`: mật khẩu **dài ít nhất 16 ký tự**. Lười nghĩ thì chạy lại dòng lệnh ở bước
  7.1 để ra một chuỗi ngẫu nhiên và dùng luôn làm mật khẩu.

Chép cả hai vào sổ.

---

## Bước 8: Render, đưa bot lên mạng

### 8.1. Tạo tài khoản

1. Vào <https://render.com>, bấm **Get Started**, chọn đăng nhập bằng **GitHub**.
2. Bấm **Authorize** để Render đọc được repo GitHub của bạn.

### 8.2. Tạo bot từ Blueprint

Repo đã có sẵn file cấu hình `render.yaml`, nên Render tự biết cách dựng bot.

1. Trong Render, bấm **New +**, chọn **Blueprint**.
2. Ở phần chọn repository, bấm kết nối GitHub nếu được hỏi, cho phép Render truy cập repo
   **lananh**, rồi chọn repo `<username-của-bạn>/lananh`.
3. **Blueprint Name:** gõ `lananh`. Branch để `main`.
4. Render đọc `render.yaml` và hiện một danh sách ô cần điền. Điền theo bảng dưới:

| Ô | Điền gì |
|---|---|
| `TELEGRAM_TOKEN` | Từ sổ (bước 2.2) |
| `ALLOWED_USER_ID` | Từ sổ (bước 2.3) |
| `DATABASE_URL` | Từ sổ (bước 4.2) |
| `SETTINGS_ENC_KEY` | Từ sổ (bước 7.1) |
| `GOOGLE_AI_STUDIO_API_KEY_1` | Từ sổ (bước 5) |
| `ADMIN_USER`, `ADMIN_PASS` | Từ sổ (bước 7.2) |
| `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `TAVILY_API_KEY` | Từ sổ (bước 6), chưa có thì để trống |
| **Mọi ô còn lại** (`ROUTER9_...`, `ZALO_...`, `ZOOM_...`, `FACEBOOK_...`, `GITHUB_RAG_TOKEN`, `AGNES_API_KEY`, `GOOGLE_AI_STUDIO_API_KEY_2`) | **Để trống** |

   Các mã `WEBHOOK_SECRET`, `DIAGNOSE_SECRET`, `ZALO_BRIDGE_SECRET` do Render tự tạo, bạn
   không phải làm gì.

5. Bấm **Apply** (hoặc **Deploy Blueprint**).
6. Render bắt đầu dựng bot, **lần đầu mất khoảng 10-15 phút**. Bấm vào service
   **lananh**, chọn tab **Logs** để xem tiến trình.

Gói Free của Render không mất tiền. Chỉ tạo **một** service: gói Free có 750 giờ/tháng,
vừa đủ cho một bot chạy 24/7.

### 8.3. Lấy địa chỉ web của bot

Ở đầu trang service **lananh** có một địa chỉ dạng:

```text
https://lananh-xxxx.onrender.com
```

Đây là nhà của bot. Bot tự báo địa chỉ này cho Telegram, bạn không cần làm gì thêm. Lưu
địa chỉ này vào sổ để dùng ở bước 9 và 10.

---

## Bước 9: Kiểm tra bot đã chạy chưa

Khi **Logs** hiện dòng `Webhook đã set tới: https://...` và trạng thái service chuyển sang
**Live** (màu xanh):

1. **Trang web:** mở `https://lananh-xxxx.onrender.com`, thấy trang chủ hiện ra là được.
2. **Cơ sở dữ liệu:** mở `https://lananh-xxxx.onrender.com/healthz`, phải thấy
   `{"status":"ok","db":"ok"}`.
3. **Telegram:** mở bot của bạn (tìm theo username ở bước 2.2), bấm **Start**, rồi thử:
   - `chào em`: bot chào lại.
   - `/help`: xem các lệnh.
   - `/status`: xem các "bộ não" AI nào đang hoạt động.
4. **Trang quản trị:** mở `https://lananh-xxxx.onrender.com/admin`, đăng nhập bằng
   `ADMIN_USER` / `ADMIN_PASS`.

🎉 Cả bốn mục đều được là bot đã chạy. Còn một bước nữa để bot không "ngủ".

---

## Bước 10: UptimeRobot, giữ bot luôn thức

Render Free **tự ngủ sau 15 phút** không có ai gọi. Bot đang ngủ thì tin nhắn đầu tiên phải
chờ gần một phút, còn bản tin sáng và nhắc việc có thể bị trễ. UptimeRobot sẽ gọi bot mỗi
5 phút để bot luôn thức.

1. Vào <https://uptimerobot.com>, bấm **Register for FREE**, đăng ký bằng Gmail, xác nhận
   email.
2. Bấm **Add New Monitor** (hoặc **New monitor**) và điền:
   - **Monitor Type:** `HTTP(s)`
   - **Friendly Name:** `lananh`
   - **URL:** `https://lananh-xxxx.onrender.com/` (địa chỉ ở bước 8.3, **có dấu `/` ở
     cuối**)
   - **Monitoring Interval:** `5 minutes`
3. Bấm **Create Monitor**.

Nên tạo thêm **monitor thứ hai** với URL `https://lananh-xxxx.onrender.com/healthz` và bật
báo qua email. Khi bot hoặc cơ sở dữ liệu gặp sự cố thật, bạn sẽ nhận được email.

✅ **Xong phần chính!** Từ giờ bot chạy 24/7 và bạn nhắn với Lan Anh qua Telegram.

---

## Phần thêm A: Dùng bot qua Zalo

Chỉ làm khi đã xong mọi bước trên và bot Telegram chạy ổn.

**Cần thêm:** **một tài khoản Zalo riêng cho bot** (số điện thoại khác với Zalo của bạn).
Bot đăng nhập vào tài khoản này và trả lời thay bạn. Kết nối Zalo dùng thư viện không chính
thức, nên **đừng dùng tài khoản Zalo chính** của bạn làm bot.

1. Mở `render.yaml` trong repo fork như bước 3.4, đổi `ZALO_ENABLED` trở lại `"true"`, bấm
   **Commit changes**. Render tự cập nhật sau khi Actions kiểm tra xong (khoảng 15-20
   phút).
2. Trong Telegram, nhắn bot: `/zalo`. Bot gửi một **mã QR**.
3. Trên điện thoại đang đăng nhập **Zalo của bot**, mở Zalo, dùng chức năng quét QR, quét
   mã đó rồi bấm xác nhận đăng nhập.
4. Nhắn bot Telegram `/zalo` lần nữa để nhận **mã ghép đôi** gồm 6 số.
5. Từ **Zalo của bạn**, nhắn cho tài khoản Zalo bot: `/pair 123456` (thay bằng mã vừa
   nhận). Mã chỉ dùng được một lần và hết hạn sau 5 phút. Xong bước này bạn là admin của
   bot Zalo.

Muốn cho người thân dùng chung bot Zalo, mỗi người có trí nhớ riêng: xem
[docs/zalo.md](zalo.md), mục "Zalo — nhiều tài khoản & phân quyền".

## Phần thêm B: Các tuỳ chọn khác

| Muốn | Làm gì |
|---|---|
| Gấp đôi lượt Gemini miễn phí | Lấy thêm một key ở bước 5 bằng **một Gmail khác**, điền vào `GOOGLE_AI_STUDIO_API_KEY_2` trên Render (service lananh → **Environment**) |
| Sao lưu dữ liệu hằng ngày | Làm theo [docs/backup-restore.md](backup-restore.md) |
| Đăng bài từ nhóm Zalo lên Facebook Page, dùng Zoom | Xem [docs/zalo.md](zalo.md) |
| Tạo ảnh bằng AI (`/anh`) | Cần key Agnes AI, điền vào `AGNES_API_KEY` |
| 9Router | Gateway AI riêng dành cho người đã tự dựng; người mới **để trống** |

Thêm hoặc sửa key sau này: vào Render → service **lananh** → **Environment** → sửa giá trị
→ **Save, rebuild, and deploy**.

---

## Gặp lỗi? Xem ở đây

Xem lỗi ở Render → service **lananh** → tab **Logs**.

| Hiện tượng / dòng log | Nguyên nhân và cách sửa |
|---|---|
| `Thiếu biến môi trường bắt buộc: ZOOM_...` | Chưa làm bước 3.4. Sửa `ZOOM_ENABLED` thành `"false"` trong `render.yaml` |
| `Thiếu biến môi trường bắt buộc: TELEGRAM_TOKEN` (hoặc biến khác) | Ô đó đang trống. Vào **Environment**, điền lại, rồi **Save, rebuild, and deploy** |
| `SETTINGS_ENC_KEY không hợp lệ` | Copy thiếu ký tự hoặc dính dấu `'`. Khoá phải đủ 44 ký tự, kết thúc bằng `=` |
| Lỗi kết nối DB, `password authentication failed`, `/healthz` báo `"db":"down"` | Sai mật khẩu, còn sót `[ ]`, hoặc copy nhầm "Direct connection". Làm lại bước 4.2 |
| Bot không trả lời trên Telegram | Kiểm tra `ALLOWED_USER_ID` là **dãy số** của bạn (bước 2.3), không phải @username. Xem Logs có lỗi gì không |
| Tin đầu tiên trả lời rất chậm | Render đang ngủ. Làm bước 10 (UptimeRobot) |
| Đã sửa code/cấu hình mà Render không cập nhật | Kiểm tra tab **Actions** trên GitHub đã bật (bước 3.3) và đã chạy xong màu xanh. Cần gấp thì vào Render → **Manual Deploy** → **Deploy latest commit** |
| Quên token Telegram | Nhắn `@BotFather` → `/mybots` → chọn bot → **API Token** |
| Lộ key ra ngoài | Vào trang dịch vụ đó xoá key cũ, tạo key mới, rồi sửa trên Render → **Environment** |

---

## Cập nhật lên bản mới

Khi repo gốc có bản mới:

1. Mở repo fork của bạn trên GitHub, bấm **Sync fork**, rồi **Update branch**.
2. GitHub Actions kiểm tra code, xong thì Render tự cập nhật bot. Bot nhắn báo cho bạn khi
   đã lên bản mới (xem lại bằng lệnh `/phienban`).

Nếu GitHub báo **xung đột (conflict)**: chọn **Discard commits** để lấy đúng bản gốc, rồi
**làm lại bước 3.4** (tắt Zoom, và cả Zalo nếu bạn chưa dùng Zalo).

---

## Ghi nhớ an toàn

- Không bao giờ dán token, key, mật khẩu vào file trên GitHub. Repo fork là **công khai**:
  ai cũng xem được. Key chỉ đặt trong Render → **Environment**.
- Không gửi token/key cho bất kỳ ai, kể cả người tự nhận là "hỗ trợ kỹ thuật".
- Giữ kỹ `SETTINGS_ENC_KEY` và mật khẩu Supabase.
- Bot chỉ là trợ lý tham khảo: phân tích cổ phiếu **không phải lời khuyên đầu tư**.

Muốn tìm hiểu sâu hơn: [README.md](../README.md),
[docs/cau-hinh-deploy.md](cau-hinh-deploy.md) (giải thích mọi biến cấu hình),
[docs/tro-ly.md](tro-ly.md) (toàn bộ tính năng và lệnh).
