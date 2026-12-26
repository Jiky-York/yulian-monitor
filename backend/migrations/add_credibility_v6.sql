-- 六维度时空核验与可信度量化：为 events 表补充 v6 字段
-- PostgreSQL 幂等脚本，可随 init_db 反复执行
-- 说明：ADD COLUMN IF NOT EXISTS 与 COMMENT ON COLUMN 重复执行均安全（后者覆盖同名注释）

ALTER TABLE events
ADD COLUMN IF NOT EXISTS temporal_score INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS propagation_score INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS credibility_detail JSON;

COMMENT ON COLUMN events.temporal_score IS '时序逻辑性评分 0-100';
COMMENT ON COLUMN events.propagation_score IS '传播合理性评分 0-100';
COMMENT ON COLUMN events.credibility_detail IS '六维可信度快照：分数/权重/分析明细 JSON';
