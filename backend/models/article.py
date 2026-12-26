from sqlalchemy import Column, Integer, String, Boolean, Text, DateTime
from sqlalchemy.sql import func
from database import Base


class Article(Base):
    __tablename__ = "articles"

    id = Column(Integer, primary_key=True, index=True)
    platform = Column(String(32), index=True, nullable=False)
    content = Column(Text, nullable=False)
    keyword = Column(String(64), index=True, nullable=False)
    publish_time = Column(String(64))
    ip_address = Column(String(64))
    likes = Column(Integer, default=0)
    comments = Column(Integer, default=0)
    shares = Column(Integer, default=0)
    user_id_social = Column(String(128))      # 社交平台用户名
    source_url = Column(Text)
    crawl_time = Column(String(32), index=True)
    ai_passed = Column(Boolean, default=True, nullable=False)
    ai_filter_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
