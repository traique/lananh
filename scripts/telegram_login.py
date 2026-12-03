"""Sinh chuỗi phiên TELEGRAM_USER_SESSION cho bot đọc nhóm/kênh Telegram (docs/telegram-nhom.md).

CHẠY TRÊN MÁY MÌNH, 1 lần (không chạy trên Render, không nhờ ai chạy hộ):

    pip install telethon==1.46.0
    python scripts/telegram_login.py

Nhập lần lượt: api_id và api_hash (my.telegram.org → API development tools), số điện thoại
(+84...), mã Telegram gửi về app, mật khẩu 2 bước nếu có. Gõ mã thẳng vào cửa sổ này, ĐỪNG
chuyển tiếp mã qua tin nhắn Telegram (Telegram sẽ huỷ mã). Script in ra chuỗi phiên: dán vào
TELEGRAM_USER_SESSION trên Render, cùng TELEGRAM_USER_API_ID và TELEGRAM_USER_API_HASH.

Chuỗi phiên = toàn quyền tài khoản Telegram: không gửi cho ai, không dán vào chat (kể cả chat
với bot). Thu hồi bất cứ lúc nào: Telegram → Cài đặt → Thiết bị → kết thúc phiên
"Lan Anh bot (chỉ đọc)".
"""

import asyncio
import getpass
import os

# Trùng channels/telegram_user._DEVICE: tên phiên hiện trong Cài đặt → Thiết bị.
DEVICE = "Lan Anh bot (chỉ đọc)"


async def login(api_id: int, api_hash: str) -> None:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    client = TelegramClient(
        StringSession(), api_id, api_hash, device_model=DEVICE, receive_updates=False
    )
    # Telethon gọi các hàm hỏi dưới đây khi cần (đồng bộ, như ví dụ chính thức của thư viện).
    await client.start(
        phone=lambda: input("Số điện thoại (dạng +84...): ").strip(),
        code_callback=lambda: input("Mã Telegram vừa gửi về app: ").strip(),
        password=lambda: getpass.getpass("Mật khẩu 2 bước (gõ ẩn): "),
    )
    me = await client.get_me()
    session = client.session.save()
    await client.disconnect()
    name = " ".join(p for p in (me.first_name, me.last_name) if p)
    print(f"\nĐã đăng nhập: {name}. Dán dòng dưới vào TELEGRAM_USER_SESSION trên Render:\n")
    print(session)
    print("\nKhông gửi chuỗi này cho ai. Xong thì đóng cửa sổ (xoá cả lịch sử terminal nếu cần).")


def main() -> None:
    api_id = int(os.getenv("TELEGRAM_USER_API_ID") or input("api_id: ").strip())
    api_hash = os.getenv("TELEGRAM_USER_API_HASH") or getpass.getpass("api_hash (gõ ẩn): ")
    asyncio.run(login(api_id, api_hash.strip()))


if __name__ == "__main__":
    main()
