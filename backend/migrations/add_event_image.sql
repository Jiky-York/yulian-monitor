-- 事件配图：events 表补充 image_url 字段
-- PostgreSQL 幂等脚本，可随 init_db 反复执行
-- 图片为 Wikimedia Commons 按类别选取的公开示意图（类别示意图，非事件现场照片）
-- 注释独立成行，便于按行去掉注释后按分号拆分

ALTER TABLE events ADD COLUMN IF NOT EXISTS image_url VARCHAR(512);
