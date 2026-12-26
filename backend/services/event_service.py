from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, desc
from models.event import Event, EventArticle, EventTimeline, EventEntity, EventTag, EventAction, EventStatus, RiskLevel
from models.article import Article
from typing import Optional, List, Dict, Any
from datetime import datetime
from utils.datetime_utils import now_bjt, start_of_today_bjt


class EventService:
    """事件服务层 - 3.0 核心服务"""

    POSITIVE_HINTS = ("支持", "点赞", "认可", "欢迎", "积极", "正面", "满意")
    NEGATIVE_HINTS = ("投诉", "愤怒", "谣言", "危机", "负面", "质疑", "维权", "冲突")

    @staticmethod
    async def create_event(
        db: AsyncSession,
        title: str,
        summary: Optional[str] = None,
        category: Optional[str] = None,
        risk_level: RiskLevel = RiskLevel.low,
    ) -> Event:
        """创建新事件"""
        event = Event(
            title=title,
            summary=summary,
            category=category,
            risk_level=risk_level,
            status=EventStatus.new,
            first_seen_at=now_bjt(),
            last_seen_at=now_bjt(),
        )
        db.add(event)
        await db.flush()
        return event

    @staticmethod
    async def get_event(db: AsyncSession, event_id: int) -> Optional[Event]:
        """获取事件详情"""
        result = await db.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()
        if event:
            await EventService.refresh_event_metrics(db, event)
        return event

    @staticmethod
    async def list_events(
        db: AsyncSession,
        skip: int = 0,
        limit: int = 20,
        status: Optional[str] = None,
        risk_level: Optional[str] = None,
        category: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> tuple[List[Event], int]:
        """获取事件列表"""
        query = select(Event)
        
        filters = []
        if status:
            filters.append(Event.status == status)
        if risk_level:
            filters.append(Event.risk_level == risk_level)
        if category:
            filters.append(Event.category == category)
        if keyword:
            filters.append(
                or_(
                    Event.title.contains(keyword),
                    Event.summary.contains(keyword)
                )
            )
        
        if filters:
            query = query.where(and_(*filters))
        
        count_result = await db.execute(select(func.count()).select_from(query.subquery()))
        total = count_result.scalar()
        
        query = query.order_by(desc(Event.last_seen_at)).offset(skip).limit(limit)
        result = await db.execute(query)
        events = result.scalars().all()

        for event in events:
            await EventService.refresh_event_metrics(db, event)
        
        return list(events), total

    @staticmethod
    async def update_event(
        db: AsyncSession,
        event_id: int,
        **kwargs
    ) -> Optional[Event]:
        """更新事件"""
        event = await EventService.get_event(db, event_id)
        if not event:
            return None
        
        for key, value in kwargs.items():
            if hasattr(event, key):
                setattr(event, key, value)
        
        event.updated_at = now_bjt()
        await db.flush()
        return event

    @staticmethod
    async def add_article_to_event(
        db: AsyncSession,
        event_id: int,
        article_id: int,
        relevance_score: float = 1.0,
        is_key_article: bool = False,
    ) -> EventArticle:
        """将文章关联到事件"""
        event_article = EventArticle(
            event_id=event_id,
            article_id=article_id,
            relevance_score=relevance_score,
            is_key_article=1 if is_key_article else 0,
        )
        db.add(event_article)
        
        event = await EventService.get_event(db, event_id)
        if event:
            await EventService.refresh_event_metrics(db, event)
        
        await db.flush()
        return event_article

    @staticmethod
    def _estimate_sentiment_score(contents: List[str]) -> float:
        if not contents:
            return 0.0

        total_score = 0.0
        for content in contents:
            positive_hits = sum(content.count(keyword) for keyword in EventService.POSITIVE_HINTS)
            negative_hits = sum(content.count(keyword) for keyword in EventService.NEGATIVE_HINTS)
            total_score += positive_hits - negative_hits

        average = total_score / len(contents)
        return max(-1.0, min(1.0, average / 3))

    @staticmethod
    async def refresh_event_metrics(db: AsyncSession, event: Event) -> Event:
        article_result = await db.execute(
            select(Article)
            .join(EventArticle, EventArticle.article_id == Article.id)
            .where(EventArticle.event_id == event.id)
        )
        articles = list(article_result.scalars().all())

        event.article_count = len(articles)
        event.source_count = len({article.platform for article in articles})

        if articles:
            total_engagement = sum(
                (article.likes or 0) + (article.comments or 0) * 2 + (article.shares or 0) * 3
                for article in articles
            )
            event.heat_score = round(total_engagement / len(articles), 2)
            event.sentiment_score = round(
                EventService._estimate_sentiment_score([article.content for article in articles]),
                3,
            )
            # 使用平台发布时间而非爬取时间
            from datetime import datetime
            article_publish_times = []
            for article in articles:
                if article.publish_time:
                    try:
                        pt = datetime.fromisoformat(article.publish_time.replace('Z', '+00:00'))
                        article_publish_times.append(pt)
                    except (ValueError, AttributeError):
                        pass
            
            if article_publish_times:
                event.last_seen_at = max(article_publish_times)
                event.first_seen_at = min(article_publish_times)
            else:
                fallback = event.last_seen_at or event.created_at or now_bjt()
                event.last_seen_at = fallback
                event.first_seen_at = event.first_seen_at or fallback
        else:
            fallback_time = event.created_at or now_bjt()
            event.heat_score = 0.0
            event.sentiment_score = 0.0
            event.last_seen_at = event.last_seen_at or fallback_time
            event.first_seen_at = event.first_seen_at or fallback_time

        event.updated_at = now_bjt()
        await db.flush()
        return event

    @staticmethod
    async def get_event_articles(
        db: AsyncSession,
        event_id: int,
        skip: int = 0,
        limit: int = 20,
    ) -> List[Article]:
        """获取事件关联的文章"""
        query = (
            select(Article)
            .join(EventArticle, EventArticle.article_id == Article.id)
            .where(EventArticle.event_id == event_id)
            .order_by(desc(Article.created_at))
            .offset(skip)
            .limit(limit)
        )
        result = await db.execute(query)
        return list(result.scalars().all())

    @staticmethod
    async def add_timeline_node(
        db: AsyncSession,
        event_id: int,
        node_time: datetime,
        node_type: str,
        title: str,
        description: Optional[str] = None,
        article_id: Optional[int] = None,
    ) -> EventTimeline:
        """添加事件时间线节点（补齐空值与字段长度防护）"""
        timeline = EventTimeline(
            event_id=event_id,
            node_time=node_time or now_bjt(),
            node_type=(node_type or "update").strip()[:32] or "update",
            title=(title or "事件节点").strip()[:256] or "事件节点",
            description=description,
            article_id=article_id,
        )
        db.add(timeline)
        await db.flush()
        return timeline

    @staticmethod
    async def get_event_timeline(
        db: AsyncSession,
        event_id: int,
    ) -> List[EventTimeline]:
        """获取事件时间线"""
        query = (
            select(EventTimeline)
            .where(EventTimeline.event_id == event_id)
            .order_by(EventTimeline.node_time)
        )
        result = await db.execute(query)
        return list(result.scalars().all())

    @staticmethod
    async def add_event_tag(
        db: AsyncSession,
        event_id: int,
        tag: str,
    ) -> EventTag:
        """添加事件标签（空值降级为"未分类"，并限制字段长度）"""
        event_tag = EventTag(
            event_id=event_id,
            tag=(tag or "未分类").strip()[:64] or "未分类",
        )
        db.add(event_tag)
        await db.flush()
        return event_tag

    @staticmethod
    async def add_event_entity(
        db: AsyncSession,
        event_id: int,
        entity_type: str,
        entity_name: str,
        mention_count: int = 1,
    ) -> EventEntity:
        """添加事件实体（地名、灾害类型等，只写实体名称与聚合提及次数）"""
        entity = EventEntity(
            event_id=event_id,
            entity_type=(entity_type or "other").strip()[:32] or "other",
            entity_name=(entity_name or "未知实体").strip()[:128] or "未知实体",
            mention_count=max(1, int(mention_count or 1)),
        )
        db.add(entity)
        await db.flush()
        return entity

    @staticmethod
    async def add_event_action(
        db: AsyncSession,
        event_id: int,
        action_type: str,
        action_content: str,
        operator_id: Optional[int] = None,
    ) -> EventAction:
        """记录事件处置动作"""
        action = EventAction(
            event_id=event_id,
            action_type=action_type,
            action_content=action_content,
            operator_id=operator_id,
        )
        db.add(action)
        await db.flush()
        return action

    @staticmethod
    async def get_event_statistics(db: AsyncSession) -> Dict[str, Any]:
        """获取事件统计数据"""
        total_result = await db.execute(select(func.count(Event.id)))
        total = total_result.scalar()
        
        today = start_of_today_bjt()
        today_result = await db.execute(
            select(func.count(Event.id)).where(Event.created_at >= today)
        )
        today_count = today_result.scalar()
        
        high_risk_result = await db.execute(
            select(func.count(Event.id)).where(
                or_(Event.risk_level == RiskLevel.high, Event.risk_level == RiskLevel.critical)
            )
        )
        high_risk_count = high_risk_result.scalar()
        
        active_result = await db.execute(
            select(func.count(Event.id)).where(
                Event.status.in_([EventStatus.new, EventStatus.monitoring, EventStatus.escalating])
            )
        )
        active_count = active_result.scalar()
        
        risk_dist_result = await db.execute(
            select(Event.risk_level, func.count(Event.id))
            .group_by(Event.risk_level)
        )
        # 风险等级允许为 NULL（历史数据/手工写入），此处不能对 None 取 .value
        risk_distribution = {}
        for row in risk_dist_result:
            level = getattr(row[0], "value", row[0])
            key = str(level) if level is not None else "unknown"
            risk_distribution[key] = (row[1] or 0) + risk_distribution.get(key, 0)
        
        return {
            "total": total or 0,
            "today": today_count or 0,
            "high_risk": high_risk_count or 0,
            "active": active_count or 0,
            "risk_distribution": risk_distribution,
        }
