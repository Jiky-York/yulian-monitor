"""
自动事件生成服务 - 爬取完成后自动聚合文章并创建事件
"""
import asyncio
import logging
import math
from typing import Any, Dict, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from models.article import Article
from models.event import Event, EventArticle, EventTimeline, EventTag, EventEntity, RiskLevel, EventStatus
from services.event_cluster_service import EventClusterService
from services.credibility_service import CredibilityService
from services.event_service import EventService
from services.event_summary_service import summarize
from utils.datetime_utils import BEIJING_TZ, now_bjt
from utils.geo_utils import GeoUtils
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# 从标题/摘要中抽取的灾害类型词表（长词优先，避免"山体滑坡"与"滑坡"重复）
DISASTER_TYPES = (
    "山体滑坡", "泥石流", "龙卷风", "沙尘暴", "海啸", "地震", "洪水", "暴雨",
    "台风", "滑坡", "火灾", "内涝", "暴雪", "干旱", "塌方", "高温", "寒潮",
    "山火", "冰雹",
)
MAX_METADATA_ITEMS = 6  # 单个事件最多写入的地名/标签/实体数量
MAX_CREDIBILITY_DIMENSIONS = 8  # 可信度快照最多保留的维度数
MAX_CREDIBILITY_JSON_ITEMS = 20  # 单个字典/列表最多保留的元素数
MAX_CREDIBILITY_TEXT = 500  # 快照中单段文本的最大长度


def _auto_event_limit() -> int:
    """每轮自动事件生成的文章上限；配置不可用时回退 1500，并 clamp 到 100..5000。"""
    try:
        from config import get_settings
        value = int(get_settings().auto_event_limit)
    except Exception as e:
        logger.warning(f"读取 auto_event_limit 失败，回退 1500: {e}")
        value = 1500
    return max(100, min(5000, value))


class AutoEventService:
    """自动事件生成服务"""
    
    @staticmethod
    async def auto_create_events_from_recent_articles(
        db: AsyncSession,
        hours: int = 24,
        auto_approve: bool = True
    ) -> List[Event]:
        """
        从最近的文章中自动创建事件
        
        Args:
            db: 数据库会话
            hours: 查找最近多少小时的文章
            auto_approve: 是否自动审核通过（True=直接创建，False=需要人工审核）
        
        Returns:
            创建的事件列表
        """
        logger.info(f"开始自动事件生成，查找最近 {hours} 小时的文章")
        
        # 1. 获取最近的未关联事件的文章
        time_threshold = now_bjt() - timedelta(hours=hours)
        
        # 查找未关联到任何事件的文章
        result = await db.execute(
            select(Article)
            .where(
                and_(
                    Article.created_at >= time_threshold,
                    Article.ai_passed == True,  # 只处理AI通过的文章
                    ~Article.id.in_(
                        select(EventArticle.article_id)
                    )
                )
            )
            .order_by(Article.created_at.desc())
            .limit(_auto_event_limit())  # 限制数量，避免一次处理太多
        )
        unlinked_articles = list(result.scalars().all())
        
        if not unlinked_articles:
            logger.info("没有需要处理的新文章")
            return []
        
        logger.info(f"找到 {len(unlinked_articles)} 篇未关联文章")
        
        # 2. 使用AI聚类识别事件
        clusters = await EventClusterService.cluster_articles(unlinked_articles)
        
        if not clusters:
            logger.warning("AI聚类未识别出任何事件")
            return []
        
        logger.info(f"识别出 {len(clusters)} 个潜在事件")
        
        prepared_clusters = await AutoEventService._prepare_clusters(
            clusters,
            unlinked_articles,
        )

        # 3. 为每个聚类创建事件（数据库写入保持串行，避免共享 session 并发问题）
        created_events = []
        for prepared in prepared_clusters:
            try:
                event = await AutoEventService._create_event_from_cluster(
                    db,
                    prepared["cluster"],
                    prepared["articles"],
                    prepared["credibility"],
                    auto_approve,
                )
                if event:
                    created_events.append(event)
            except Exception as e:
                logger.error(f"创建事件失败: {e}", exc_info=True)
                continue
        
        await db.commit()
        logger.info(f"成功创建 {len(created_events)} 个事件")
        return created_events
    
    @staticmethod
    async def _prepare_clusters(
        clusters: List[dict],
        all_articles: List[Article],
    ) -> List[dict]:
        semaphore = asyncio.Semaphore(4)
        # 先建 id -> article 映射，每簇查文章由 O(n) 降为 O(k)
        articles_by_id = {a.id: a for a in all_articles}

        async def _prepare(cluster: dict) -> Optional[dict]:
            event_title = cluster.get("event_title", "未命名事件")
            article_ids = set(cluster.get("article_ids", []) or [])
            cluster_articles = [articles_by_id[aid] for aid in article_ids if aid in articles_by_id]
            if not cluster_articles:
                logger.warning(f"事件 {event_title} 没有关联文章，跳过")
                return None

            async with semaphore:
                credibility = await CredibilityService.calculate_credibility(
                    cluster_articles,
                    event_title,
                )

            return {
                "cluster": cluster,
                "articles": cluster_articles,
                "credibility": credibility,
            }

        results = await asyncio.gather(*(_prepare(cluster) for cluster in clusters), return_exceptions=True)

        prepared_clusters = []
        for cluster, result in zip(clusters, results):
            if isinstance(result, Exception):
                logger.error(f"预处理事件失败: {cluster.get('event_title', '未命名事件')} - {result}", exc_info=True)
                continue
            if result is not None:
                prepared_clusters.append(result)
        return prepared_clusters

    @staticmethod
    def _safe_score(value: Any) -> int:
        """可信度分值防护：None / 非法值降级为 0，并限制在 0-100"""
        try:
            return max(0, min(100, int(float(value))))
        except (TypeError, ValueError, OverflowError):
            return 0

    @staticmethod
    def _json_safe(value: Any, depth: int = 0) -> Any:
        """把可信度快照转成可 JSON 序列化的纯数据，避免 datetime / 自定义对象阻塞入库"""
        if depth > 3:
            return None
        if value is None or isinstance(value, (bool, int)):
            return value
        if isinstance(value, str):
            return value[:MAX_CREDIBILITY_TEXT]
        if isinstance(value, float):
            return value if math.isfinite(value) else 0.0
        if isinstance(value, dict):
            result = {}
            for index, (key, item) in enumerate(value.items()):
                if index >= MAX_CREDIBILITY_JSON_ITEMS:
                    break
                result[str(key)[:64]] = AutoEventService._json_safe(item, depth + 1)
            return result
        if isinstance(value, (list, tuple, set)):
            return [
                AutoEventService._json_safe(item, depth + 1)
                for item in list(value)[:MAX_CREDIBILITY_JSON_ITEMS]
            ]
        return str(value)[:MAX_CREDIBILITY_TEXT]

    @staticmethod
    def _credibility_snapshot(credibility: Dict[str, Any]) -> Dict[str, Any]:
        """组装六维可信度快照（分数/权重/分析），只保留可序列化的摘要"""
        dimensions = credibility.get("dimensions")
        dimension_summary = {}
        if isinstance(dimensions, dict):
            for index, (key, item) in enumerate(dimensions.items()):
                if index >= MAX_CREDIBILITY_DIMENSIONS:
                    break
                name = str(key)[:64]
                if not isinstance(item, dict):
                    dimension_summary[name] = AutoEventService._json_safe(item)
                    continue
                dimension_summary[name] = {
                    "name": AutoEventService._json_safe(item.get("name") or item.get("label")),
                    "score": AutoEventService._safe_score(item.get("score")),
                    "weight": AutoEventService._json_safe(item.get("weight")),
                    "weight_percent": AutoEventService._json_safe(item.get("weight_percent")),
                    "reason": AutoEventService._json_safe(item.get("reason")),
                    "analysis": AutoEventService._json_safe(item.get("analysis")),
                }
        weights = credibility.get("weights")
        return {
            "overall_score": AutoEventService._safe_score(credibility.get("overall_score")),
            "article_count": AutoEventService._json_safe(credibility.get("article_count")),
            "platform_count": AutoEventService._json_safe(credibility.get("platform_count")),
            "weights": AutoEventService._json_safe(weights if isinstance(weights, dict) else {}),
            "dimensions": dimension_summary,
            "conclusion": AutoEventService._json_safe(
                credibility.get("conclusion") or credibility.get("credibility_conclusion")
            ),
        }

    @staticmethod
    def _apply_credibility_snapshot(event: Event, credibility: dict) -> None:
        """把可信度评估结果写入事件新列；异常只记日志，绝不阻断事件生成"""
        try:
            data = credibility if isinstance(credibility, dict) else {}
            event.temporal_score = AutoEventService._safe_score(data.get("temporal_score"))
            event.propagation_score = AutoEventService._safe_score(data.get("propagation_score"))
            event.credibility_detail = AutoEventService._credibility_snapshot(data)
        except Exception as e:
            logger.warning(f"事件可信度快照写入降级: {e}", exc_info=True)

    @staticmethod
    async def _create_event_from_cluster(
        db: AsyncSession,
        cluster: dict,
        cluster_articles: List[Article],
        credibility: dict,
        auto_approve: bool
    ) -> Optional[Event]:
        """从聚类数据创建事件"""
        credibility = credibility if isinstance(credibility, dict) else {}
        event_title = cluster.get("event_title", "未命名事件")
        summary = cluster.get("summary", "")
        category = cluster.get("category", "其他")
        risk_level_str = cluster.get("risk_level", "low")

        # 转换风险等级
        risk_level_map = {
            "low": RiskLevel.low,
            "medium": RiskLevel.medium,
            "high": RiskLevel.high,
            "critical": RiskLevel.critical
        }
        risk_level = risk_level_map.get(risk_level_str, RiskLevel.low)

        if not cluster_articles:
            logger.warning(f"事件 {event_title} 没有关联文章，跳过")
            return None

        # 创建事件 - 使用平台发布时间而非爬取时间
        article_times = []
        for a in cluster_articles:
            if a.publish_time:
                try:
                    pt = datetime.fromisoformat(a.publish_time.replace('Z', '+00:00'))
                    article_times.append(pt)
                except (ValueError, AttributeError):
                    pass
        fallback_time = now_bjt()

        # 规则层面的概括与重分类：短中文标题 / 摘要 / 固定 7 类 / 类别示意图
        # （Wikimedia Commons 公开类别示意图，非事件现场照片）
        seen_time = min(article_times) if article_times else fallback_time
        brief = summarize(title=event_title, summary=summary, category=category,
                          time_hint=seen_time.isoformat() if seen_time else "")

        event = Event(
            title=brief["title"],
            summary=brief["summary"],
            category=brief["category"],
            image_url=brief["image_url"],
            risk_level=risk_level,
            status=EventStatus.monitoring if auto_approve else EventStatus.new,
            first_seen_at=min(article_times) if article_times else fallback_time,
            last_seen_at=max(article_times) if article_times else fallback_time,
            credibility_score=AutoEventService._safe_score(credibility.get("overall_score")),
            source_credibility=AutoEventService._safe_score(credibility.get("source_score")),
            verification_score=AutoEventService._safe_score(credibility.get("verification_score")),
            spatial_score=AutoEventService._safe_score(credibility.get("spatial_score")),
            feature_score=AutoEventService._safe_score(credibility.get("feature_score")),
            credibility_conclusion=credibility.get("conclusion") or ""
        )

        # 六维可信度快照写入新列（时序分、传播分、维度/权重摘要）
        AutoEventService._apply_credibility_snapshot(event, credibility)

        db.add(event)
        await db.flush()  # 获取event.id
        
        # 关联文章
        for article in cluster_articles:
            event_article = EventArticle(
                event_id=event.id,
                article_id=article.id,
                relevance_score=1.0,
                is_key_article=0
            )
            db.add(event_article)
        
        # 刷新事件指标
        await EventService.refresh_event_metrics(db, event)

        # 事件创建成功后补齐时间线首节点、标签与实体；用保存点隔离，
        # 元数据写入失败时只回滚元数据，不影响事件本身入库
        try:
            async with db.begin_nested():
                await AutoEventService._write_event_metadata(db, event)
        except Exception as e:
            logger.warning(f"事件 {event.id} 元数据补齐失败（不影响事件创建）: {e}", exc_info=True)

        logger.info(f"创建事件: {event_title} (ID: {event.id}), 关联 {len(cluster_articles)} 篇文章")
        return event

    @staticmethod
    def _extract_metadata_terms(event: Event) -> tuple:
        """从标题/摘要抽取地名与灾害类型，长词优先去重"""
        text = f"{event.title or ''} {event.summary or ''}"
        locations = GeoUtils.extract_locations_from_text(text, limit=MAX_METADATA_ITEMS)

        disasters = []
        for name in sorted(DISASTER_TYPES, key=len, reverse=True):
            if name in text and not any(name in accepted for accepted in disasters):
                disasters.append(name)
            if len(disasters) >= MAX_METADATA_ITEMS:
                break
        return locations, disasters, text

    @staticmethod
    async def _write_event_metadata(db: AsyncSession, event: Event) -> None:
        """
        写入事件时间线首节点、灾害/分类标签与地名/灾害实体。
        只写聚合指标与文本抽取结果，不写原文、用户 ID 或个人敏感信息。
        """
        locations, disasters, text = AutoEventService._extract_metadata_terms(event)
        risk_level = getattr(event.risk_level, "value", event.risk_level) or "low"

        # 时间线首节点：事件发现（node_type=discovery，重复执行时幂等）
        existing_node = await db.execute(
            select(EventTimeline.id)
            .where(EventTimeline.event_id == event.id, EventTimeline.node_type == "discovery")
            .limit(1)
        )
        if existing_node.scalar_one_or_none() is None:
            node_time = event.first_seen_at or now_bjt()
            if node_time.tzinfo is None:
                node_time = node_time.replace(tzinfo=BEIJING_TZ)
            description = (
                f"事件发现：自动聚类识别，关联文章 {event.article_count or 0} 篇，"
                f"覆盖平台 {event.source_count or 0} 个，热度 {event.heat_score or 0:.1f}，"
                f"风险等级 {risk_level}，可信度 {event.credibility_score or 0} 分。"
                "仅记录聚合指标，不含原文与用户标识。"
            )
            await EventService.add_timeline_node(
                db,
                event_id=event.id,
                node_time=node_time,
                node_type="discovery",
                title="事件发现",
                description=description,
            )

        # 一次性读取已有标签与实体，避免逐条查询（幂等去重）
        existing_tags = set((await db.execute(
            select(EventTag.tag).where(EventTag.event_id == event.id)
        )).scalars().all())
        entity_rows = (await db.execute(
            select(EventEntity.entity_type, EventEntity.entity_name)
            .where(EventEntity.event_id == event.id)
        )).all()
        existing_entities = {(row[0], row[1]) for row in entity_rows}

        # 标签：灾害类型 + 事件分类
        tags = list(disasters)
        if event.category and event.category not in tags:
            tags.append(event.category)
        for tag in tags[:MAX_METADATA_ITEMS]:
            if tag and tag not in existing_tags:
                await EventService.add_event_tag(db, event_id=event.id, tag=tag)
                existing_tags.add(tag)

        # 实体：地名（location）与灾害类型（disaster_type），仅记录聚合提及次数
        entities = [("location", name) for name in locations]
        entities += [("disaster_type", name) for name in disasters]
        for entity_type, name in entities[:MAX_METADATA_ITEMS * 2]:
            key = (entity_type, name)
            if key in existing_entities:
                continue
            await EventService.add_event_entity(
                db,
                event_id=event.id,
                entity_type=entity_type,
                entity_name=name,
                mention_count=max(1, text.count(name)),
            )
            existing_entities.add(key)
