from sqlalchemy import Column, Integer, String, Text, DateTime, Float, ForeignKey, Enum, Table, JSON
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
import enum
from database import Base


class EventStatus(str, enum.Enum):
    """事件状态"""
    new = "new"                    # 新发现
    monitoring = "monitoring"      # 监控中
    escalating = "escalating"      # 升级中
    handling = "handling"          # 处理中
    resolved = "resolved"          # 已解决
    archived = "archived"          # 已归档


class RiskLevel(str, enum.Enum):
    """风险等级"""
    low = "low"           # 低风险
    medium = "medium"     # 中风险
    high = "high"         # 高风险
    critical = "critical" # 重大风险


class Event(Base):
    """事件模型 - 3.0 核心实体"""
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(256), nullable=False)
    summary = Column(Text, nullable=True)
    category = Column(String(64), index=True, nullable=True)
    # 类别示意图（Wikimedia Commons 公开图片），不是事件现场照片
    image_url = Column(String(512), nullable=True)
    status = Column(Enum(EventStatus), default=EventStatus.new, index=True)
    heat_score = Column(Float, default=0.0)
    sentiment_score = Column(Float, default=0.0)
    risk_level = Column(Enum(RiskLevel), default=RiskLevel.low, index=True)
    first_seen_at = Column(DateTime(timezone=True), nullable=True)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    article_count = Column(Integer, default=0)
    source_count = Column(Integer, default=0)
    
    # 可信度评分字段
    credibility_score = Column(Integer, default=0)  # 综合可信度 0-100
    source_credibility = Column(Integer, default=0)  # 信源分
    verification_score = Column(Integer, default=0)  # 交叉验证分
    spatial_score = Column(Integer, default=0)  # 空间验证分
    feature_score = Column(Integer, default=0)  # 特征识别分
    temporal_score = Column(Integer, default=0)  # 时序逻辑分
    propagation_score = Column(Integer, default=0)  # 传播合理性分
    credibility_detail = Column(JSON, nullable=True)  # 六维可信度快照（分数/权重/分析）
    credibility_conclusion = Column(Text, nullable=True)  # 可信度结论
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    articles = relationship("EventArticle", back_populates="event")
    timelines = relationship("EventTimeline", back_populates="event")
    entities = relationship("EventEntity", back_populates="event")
    tags = relationship("EventTag", back_populates="event")
    actions = relationship("EventAction", back_populates="event")


class EventArticle(Base):
    """事件与文章关联表"""
    __tablename__ = "event_articles"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), index=True)
    article_id = Column(Integer, ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    relevance_score = Column(Float, default=1.0)
    is_key_article = Column(Integer, default=0)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    event = relationship("Event", back_populates="articles")


class EventTimeline(Base):
    """事件时间线"""
    __tablename__ = "event_timelines"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), index=True)
    node_time = Column(DateTime(timezone=True), nullable=False)
    node_type = Column(String(32), nullable=False)
    title = Column(String(256), nullable=False)
    description = Column(Text, nullable=True)
    article_id = Column(Integer, ForeignKey("articles.id", ondelete="SET NULL"), nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    event = relationship("Event", back_populates="timelines")


class EventEntity(Base):
    """事件相关实体（人名、地名、机构等）"""
    __tablename__ = "event_entities"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), index=True)
    entity_type = Column(String(32), nullable=False)
    entity_name = Column(String(128), nullable=False)
    mention_count = Column(Integer, default=1)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    event = relationship("Event", back_populates="entities")


class EventTag(Base):
    """事件标签"""
    __tablename__ = "event_tags"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), index=True)
    tag = Column(String(64), nullable=False)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    event = relationship("Event", back_populates="tags")


class EventAction(Base):
    """事件处置动作记录"""
    __tablename__ = "event_actions"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), index=True)
    action_type = Column(String(32), nullable=False)
    action_content = Column(Text, nullable=False)
    operator_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    event = relationship("Event", back_populates="actions")
