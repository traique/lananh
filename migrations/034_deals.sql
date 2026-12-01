-- Kho khuyến mãi (services/deals): mỗi chương trình/voucher gom được từ trang khuyến
-- mãi của các chuỗi điện máy và trung tâm thương mại là 1 dòng, khoá theo url_key
-- (link đã chuẩn hoá: bỏ utm, www, "/" cuối). Gom lại thấy link cũ thì chỉ cập nhật
-- last_seen/title/score, giữ first_seen - bản tin khuyến mãi chỉ gửi deal có
-- first_seen sau lần gửi trước. Dòng không còn thấy trên trang nguồn quá
-- RETENTION_DEALS_DAYS ngày bị services/db_maintenance.py xoá theo lô.
CREATE TABLE IF NOT EXISTS deals (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL,
    group_key TEXT NOT NULL,
    url_key TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    discount_pct INTEGER,
    score INTEGER NOT NULL DEFAULT 0,
    published_at TIMESTAMPTZ,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_deals_url_key ON deals (url_key);
CREATE INDEX IF NOT EXISTS idx_deals_first_seen ON deals (first_seen DESC);
CREATE INDEX IF NOT EXISTS idx_deals_last_seen ON deals (last_seen);
