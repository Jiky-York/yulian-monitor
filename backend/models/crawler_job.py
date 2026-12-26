from sqlalchemy import Column, Integer, String, Text, DateTime, Float, Enum, JSON
from sqlalchemy.sql import func
import enum
from database import Base


class CrawlerJobStatus(str, enum.Enum):
    """爬虫任务状态"""
    pending = "pending"      # 待执行
    running = "running"      # 执行中
    completed = "completed"  # 已完成
    failed = "failed"        # 失败
    cancelled = "cancelled"  # 已取消


class CrawlerJob(Base):
    """爬虫任务记录"""
    __tablename__ = "crawler_jobs"

    id = Column(Integer, primary_key=True, index=True)
    keyword = Column(String(128), nullable=False, index=True)
    platform = Column(String(32), nullable=False)
    max_results = Column(Integer, default=20)
    
    status = Column(Enum(CrawlerJobStatus), default=CrawlerJobStatus.pending, index=True)
    
    # 执行结果
    articles_collected = Column(Integer, default=0)
    articles_passed = Column(Integer, default=0)  # AI过滤通过数量
    articles_filtered = Column(Integer, default=0)  # AI过滤掉数量
    
    # 质量评分
    quality_score = Column(Float, default=0.0)  # 0-100，基于通过率和相关性
    
    # 执行时间
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    
    # 错误信息
    error_message = Column(Text, nullable=True)
    
    # 额外元数据
    job_metadata = Column(JSON, nullable=True)  # 存储额外信息如触发来源、用户等
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
