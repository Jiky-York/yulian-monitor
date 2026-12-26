-- 为events表添加可信度评分字段
-- 用于存储AI生成的事件可信度评估结果

ALTER TABLE events 
ADD COLUMN IF NOT EXISTS credibility_score INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS source_credibility INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS verification_score INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS spatial_score INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS feature_score INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS credibility_conclusion TEXT;

COMMENT ON COLUMN events.credibility_score IS '综合可信度评分 0-100';
COMMENT ON COLUMN events.source_credibility IS '信源可信度评分 0-100';
COMMENT ON COLUMN events.verification_score IS '交叉验证评分 0-100';
COMMENT ON COLUMN events.spatial_score IS '空间验证评分 0-100';
COMMENT ON COLUMN events.feature_score IS '特征识别评分 0-100';
COMMENT ON COLUMN events.credibility_conclusion IS 'AI生成的可信度结论';
