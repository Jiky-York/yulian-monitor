from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, Float, ForeignKey, JSON, Enum
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
import enum
from database import Base


class WarningStatus(str, enum.Enum):
    """预警状态"""
    new = "new"                  # 新告警
    acknowledged = "acknowledged" # 已确认
    handling = "handling"         # 处理中
    resolved = "resolved"         # 已解决
    ignored = "ignored"           # 已忽略
    false_alarm = "false_alarm"   # 误报


class WarningRule(Base):
    """预警规则 - 从 AlertRule 升级"""
    __tablename__ = "warning_rules"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    keywords = Column(JSON, default=list)
    platforms = Column(JSON, default=list)
    threshold = Column(Integer, default=1)
    risk_threshold = Column(Float, default=0.0)
    sentiment_threshold = Column(Float, default=0.0)
    time_window = Column(Integer, default=24)
    notification_methods = Column(JSON, default=list)
    enabled = Column(Boolean, default=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class WarningRecord(Base):
    """预警记录 - 实际触发的告警"""
    __tablename__ = "warning_records"

    id = Column(Integer, primary_key=True, index=True)
    rule_id = Column(Integer, ForeignKey("warning_rules.id", ondelete="SET NULL"), nullable=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(256), nullable=False)
    description = Column(Text, nullable=True)
    risk_level = Column(String(32), nullable=False)
    status = Column(Enum(WarningStatus), default=WarningStatus.new, index=True)
    trigger_count = Column(Integer, default=1)
    assigned_to = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    actions = relationship("WarningAction", back_populates="warning")


class WarningAction(Base):
    """预警处置动作记录"""
    __tablename__ = "warning_actions"

    id = Column(Integer, primary_key=True, index=True)
    warning_id = Column(Integer, ForeignKey("warning_records.id", ondelete="CASCADE"), index=True)
    action_type = Column(String(32), nullable=False)
    action_content = Column(Text, nullable=False)
    operator_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    warning = relationship("WarningRecord", back_populates="actions")


class WarningNotification(Base):
    """预警通知记录"""
    __tablename__ = "warning_notifications"

    id = Column(Integer, primary_key=True, index=True)
    warning_id = Column(Integer, ForeignKey("warning_records.id", ondelete="CASCADE"), index=True)
    notification_method = Column(String(32), nullable=False)
    recipient = Column(String(128), nullable=False)
    content = Column(Text, nullable=False)
    sent = Column(Boolean, default=False)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
