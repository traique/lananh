-- Nhóm/kênh Telegram chủ bot theo dõi (/themnhomtl, /xoanhomtl; channels/telegram_groups.py).
-- Chỉ lưu danh sách theo dõi: tin nhắn đọc thẳng từ máy chủ Telegram khi gõ /dangnoitl,
-- /tongkettl (channels/telegram_user.py), không có bảng lưu tin.
-- chat_id: ID có dấu của Telethon (kênh/siêu nhóm -100..., nhóm thường âm). username: tên
-- công khai để đọc lại kênh chưa tham gia sau khi khởi động lại ('' = riêng tư).
CREATE TABLE IF NOT EXISTS telegram_groups (
    chat_id BIGINT PRIMARY KEY,
    alias TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    is_channel BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
