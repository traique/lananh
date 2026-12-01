-- Kho khuyến mãi (services/deals): thêm deal ở mức SẢN PHẨM (flash sale Thế Giới Di Động,
-- Điện máy Xanh, trang chiến dịch Điện Máy Chợ Lớn): kind = 'product' kèm giá sau giảm
-- và giá cũ (đồng). Dòng cũ là chương trình/bài khuyến mãi: kind = 'promo'.
ALTER TABLE deals ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'promo';
ALTER TABLE deals ADD COLUMN IF NOT EXISTS price BIGINT;
ALTER TABLE deals ADD COLUMN IF NOT EXISTS old_price BIGINT;
CREATE INDEX IF NOT EXISTS idx_deals_kind_seen ON deals (kind, last_seen DESC);
