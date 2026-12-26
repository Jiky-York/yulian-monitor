from sqlalchemy import Column, Integer, String, Boolean, DateTime, JSON
from sqlalchemy.sql import func
from database import Base


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    keywords = Column(JSON, default=list)   # list of strings
    platforms = Column(JSON, default=list)  # ["微博","抖音","小红书"]
    threshold = Column(Integer, default=1)
    enabled = Column(Boolean, default=True)
    created_by = Column(Integer, nullable=True)  # user.id
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
