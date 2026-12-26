from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, desc
from models.warning import WarningRule, WarningRecord, WarningAction, WarningNotification, WarningStatus
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime
from utils.datetime_utils import now_bjt, start_of_today_bjt

# 综合严重度 -> 预警记录的风险等级
_SEVERITY_LEVELS = ((0.8, "critical"), (0.6, "high"), (0.35, "medium"))


def _to_int(value: Any) -> int:
    """容忍 None / 非法字符串的整数转换"""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _to_float(value: Any) -> float:
    """容忍 None / 非法字符串的浮点转换"""
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _severity_to_level(severity: float) -> str:
    """把综合严重度映射为预警风险等级"""
    for boundary, level in _SEVERITY_LEVELS:
        if severity >= boundary:
            return level
    return "low"


class WarningService:
    """预警服务层"""

    @staticmethod
    async def create_warning_rule(
        db: AsyncSession,
        name: str,
        keywords: List[str],
        platforms: List[str],
        threshold: int = 1,
        risk_threshold: float = 0.0,
        sentiment_threshold: float = 0.0,
        enabled: bool = True,
        created_by: Optional[int] = None,
    ) -> WarningRule:
        """创建预警规则"""
        rule = WarningRule(
            name=name,
            keywords=keywords,
            platforms=platforms,
            threshold=threshold,
            risk_threshold=risk_threshold,
            sentiment_threshold=sentiment_threshold,
            enabled=enabled,
            created_by=created_by,
        )
        db.add(rule)
        await db.flush()
        return rule

    @staticmethod
    async def update_warning_rule(
        db: AsyncSession,
        rule_id: int,
        **kwargs,
    ) -> Optional[WarningRule]:
        rule = await WarningService.get_warning_rule(db, rule_id)
        if not rule:
            return None

        for key, value in kwargs.items():
            if hasattr(rule, key):
                setattr(rule, key, value)

        rule.updated_at = now_bjt()
        await db.flush()
        return rule

    @staticmethod
    async def delete_warning_rule(db: AsyncSession, rule_id: int) -> bool:
        rule = await WarningService.get_warning_rule(db, rule_id)
        if not rule:
            return False

        await db.delete(rule)
        return True

    @staticmethod
    async def get_warning_rule(db: AsyncSession, rule_id: int) -> Optional[WarningRule]:
        """获取预警规则"""
        result = await db.execute(select(WarningRule).where(WarningRule.id == rule_id))
        return result.scalar_one_or_none()

    @staticmethod
    async def list_warning_rules(
        db: AsyncSession,
        skip: int = 0,
        limit: int = 20,
        enabled: Optional[bool] = None,
    ) -> tuple[List[WarningRule], int]:
        """获取预警规则列表"""
        query = select(WarningRule)
        
        if enabled is not None:
            query = query.where(WarningRule.enabled == enabled)
        
        count_result = await db.execute(select(func.count()).select_from(query.subquery()))
        total = count_result.scalar() or 0
        
        query = query.order_by(desc(WarningRule.created_at)).offset(skip).limit(limit)
        result = await db.execute(query)
        rules = result.scalars().all()
        
        return list(rules), total

    @staticmethod
    async def create_warning_record(
        db: AsyncSession,
        rule_id: Optional[int],
        event_id: Optional[int],
        title: str,
        description: Optional[str],
        risk_level: str,
    ) -> WarningRecord:
        """创建预警记录"""
        record = WarningRecord(
            rule_id=rule_id,
            event_id=event_id,
            title=title,
            description=description,
            risk_level=risk_level,
            status=WarningStatus.new,
        )
        db.add(record)
        await db.flush()
        return record

    @staticmethod
    def evaluate_rule(rule: WarningRule, metrics: Dict[str, Any]) -> Dict[str, Any]:
        """
        规则求值的公共方法：按 threshold / risk_threshold / sentiment_threshold
        对聚合指标求值（纯计算，不访问数据库、不接触原文与用户标识）。

        metrics 支持：article_count（窗口内文章数）、heat_score（篇均热度）、
        event_risk_score（事件风险等级归一化分）、sentiment_intensity（情绪强度 0-1）、
        has_sentiment_data（是否具备事件情绪数据，缺省视为有）。

        返回 matched / risk_score / severity / risk_level / reasons 等，供求值引擎
        决定是否幂等创建预警记录；指标缺失时对应阈值降级为不限制。
        """
        article_count = max(0, _to_int(metrics.get("article_count")))
        heat_score = max(0.0, _to_float(metrics.get("heat_score")))
        sentiment_intensity = min(1.0, abs(_to_float(metrics.get("sentiment_intensity"))))
        event_risk_score = min(1.0, max(0.0, _to_float(metrics.get("event_risk_score"))))
        has_sentiment_data = bool(metrics.get("has_sentiment_data", True))

        threshold = max(1, _to_int(rule.threshold) or 1)
        risk_threshold = min(1.0, max(0.0, _to_float(rule.risk_threshold)))
        sentiment_threshold = min(1.0, max(0.0, _to_float(rule.sentiment_threshold)))

        # 篇均热度折算为风险分（500 次互动视为满分），与事件风险等级取较大值
        heat_risk_score = min(1.0, heat_score / 500.0)
        risk_score = max(event_risk_score, heat_risk_score)
        volume_factor = min(1.0, article_count / float(threshold * 3))
        severity = min(
            1.0,
            0.6 * risk_score + 0.25 * volume_factor + 0.15 * sentiment_intensity,
        )

        reasons: List[str] = []
        matched = article_count >= threshold
        if matched:
            reasons.append(f"窗口内命中文章 {article_count} 条，达到阈值 {threshold} 条")
        else:
            reasons.append(f"窗口内命中文章 {article_count} 条，未达到阈值 {threshold} 条")

        if risk_threshold > 0:
            if risk_score >= risk_threshold:
                reasons.append(f"风险分 {risk_score:.2f} 达到阈值 {risk_threshold:.2f}")
            else:
                matched = False
                reasons.append(f"风险分 {risk_score:.2f} 低于阈值 {risk_threshold:.2f}")

        if sentiment_threshold > 0 and has_sentiment_data:
            if sentiment_intensity >= sentiment_threshold:
                reasons.append(f"情绪强度 {sentiment_intensity:.2f} 达到阈值 {sentiment_threshold:.2f}")
            else:
                matched = False
                reasons.append(f"情绪强度 {sentiment_intensity:.2f} 低于阈值 {sentiment_threshold:.2f}")

        return {
            "matched": matched,
            "risk_score": round(risk_score, 3),
            "severity": round(severity, 3),
            "risk_level": _severity_to_level(severity),
            "article_count": article_count,
            "heat_score": round(heat_score, 2),
            "sentiment_intensity": round(sentiment_intensity, 3),
            "reasons": reasons,
        }

    @staticmethod
    def build_dedup_key(
        rule_id: Optional[int],
        event_id: Optional[int],
        title: str,
    ) -> Tuple[Optional[int], str, str]:
        """构造幂等去重键：同规则 + 同事件，或同规则 + 同关键词标题"""
        if event_id is not None:
            return (rule_id, "event", str(event_id))
        return (rule_id, "keyword", (title or "").strip())

    @staticmethod
    async def create_warning_notification(
        db: AsyncSession,
        warning_id: int,
        notification_method: str,
        recipient: str,
        content: str,
        sent: bool = False,
        sent_at: Optional[datetime] = None,
    ) -> WarningNotification:
        """创建预警通知记录（recipient 只写角色组/站内收件箱，不写个人账号）"""
        notification = WarningNotification(
            warning_id=warning_id,
            notification_method=notification_method[:32],
            recipient=recipient[:128],
            content=content,
            sent=sent,
            sent_at=sent_at,
        )
        db.add(notification)
        await db.flush()
        return notification

    @staticmethod
    async def get_warning_record(db: AsyncSession, record_id: int) -> Optional[WarningRecord]:
        """获取预警记录"""
        result = await db.execute(select(WarningRecord).where(WarningRecord.id == record_id))
        return result.scalar_one_or_none()

    @staticmethod
    async def list_warning_records(
        db: AsyncSession,
        skip: int = 0,
        limit: int = 20,
        status: Optional[str] = None,
        risk_level: Optional[str] = None,
    ) -> tuple[List[WarningRecord], int]:
        """获取预警记录列表"""
        query = select(WarningRecord)
        
        filters = []
        if status:
            filters.append(WarningRecord.status == status)
        if risk_level:
            filters.append(WarningRecord.risk_level == risk_level)
        
        if filters:
            query = query.where(and_(*filters))
        
        count_result = await db.execute(select(func.count()).select_from(query.subquery()))
        total = count_result.scalar() or 0
        
        query = query.order_by(desc(WarningRecord.created_at)).offset(skip).limit(limit)
        result = await db.execute(query)
        records = result.scalars().all()
        
        return list(records), total

    @staticmethod
    async def update_warning_record(
        db: AsyncSession,
        record_id: int,
        **kwargs
    ) -> Optional[WarningRecord]:
        """更新预警记录"""
        record = await WarningService.get_warning_record(db, record_id)
        if not record:
            return None
        
        for key, value in kwargs.items():
            if hasattr(record, key):
                setattr(record, key, value)
        
        record.updated_at = now_bjt()
        await db.flush()
        return record

    @staticmethod
    async def add_warning_action(
        db: AsyncSession,
        warning_id: int,
        action_type: str,
        action_content: str,
        operator_id: Optional[int] = None,
    ) -> WarningAction:
        """添加预警处置动作"""
        action = WarningAction(
            warning_id=warning_id,
            action_type=action_type,
            action_content=action_content,
            operator_id=operator_id,
        )
        db.add(action)
        await db.flush()
        return action

    @staticmethod
    async def get_warning_statistics(db: AsyncSession) -> Dict[str, Any]:
        """获取预警统计数据"""
        total_result = await db.execute(select(func.count(WarningRecord.id)))
        total = total_result.scalar() or 0
        
        new_result = await db.execute(
            select(func.count(WarningRecord.id)).where(WarningRecord.status == WarningStatus.new)
        )
        new_count = new_result.scalar() or 0
        
        handling_result = await db.execute(
            select(func.count(WarningRecord.id)).where(
                WarningRecord.status.in_([WarningStatus.acknowledged, WarningStatus.handling])
            )
        )
        handling_count = handling_result.scalar() or 0
        
        today = start_of_today_bjt()
        today_result = await db.execute(
            select(func.count(WarningRecord.id)).where(WarningRecord.created_at >= today)
        )
        today_count = today_result.scalar() or 0
        
        return {
            "total": total,
            "new": new_count,
            "handling": handling_count,
            "today": today_count,
        }
