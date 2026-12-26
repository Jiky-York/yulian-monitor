from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, Integer, desc
from datetime import timedelta
from database import get_db
from models.article import Article
from models.user import User
from auth.dependencies import get_current_user
from typing import Dict, List
from utils.datetime_utils import now_bjt

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


@router.get("/sentiment")
async def get_sentiment_analysis(
    days: int = Query(7, ge=1, le=30),
    platform: str = Query(None),
    keyword: str = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """情感分析：统计正向/负向舆情分布"""
    cutoff = now_bjt() - timedelta(days=days)
    
    query = select(
        func.count(Article.id).label('total'),
        func.sum(func.cast(Article.ai_passed, Integer)).label('positive'),
    ).where(Article.created_at >= cutoff)
    
    if platform:
        query = query.where(Article.platform == platform)
    if keyword:
        query = query.where(Article.keyword.ilike(f"%{keyword}%"))
    
    result = await db.execute(query)
    row = result.one()
    
    total = row.total or 0
    positive = row.positive or 0
    negative = total - positive
    
    return {
        "total": total,
        "positive": positive,
        "negative": negative,
        "positive_rate": round(positive / total * 100, 2) if total > 0 else 0,
        "negative_rate": round(negative / total * 100, 2) if total > 0 else 0,
    }


@router.get("/trend")
async def get_trend_analysis(
    days: int = Query(7, ge=1, le=30),
    platform: str = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """趋势分析：按天统计文章数量变化"""
    cutoff = now_bjt() - timedelta(days=days)
    
    # 按日期分组统计
    from sqlalchemy import cast, Date
    query = select(
        cast(Article.created_at, Date).label('date'),
        func.count(Article.id).label('count'),
        func.sum(func.cast(Article.ai_passed, Integer)).label('positive_count')
    ).where(Article.created_at >= cutoff)
    
    if platform:
        query = query.where(Article.platform == platform)
    
    query = query.group_by(cast(Article.created_at, Date)).order_by(cast(Article.created_at, Date))
    
    result = await db.execute(query)
    rows = result.all()
    
    trend_data = []
    for row in rows:
        trend_data.append({
            "date": row.date.strftime("%Y-%m-%d"),
            "total": row.count,
            "positive": row.positive_count or 0,
            "negative": row.count - (row.positive_count or 0)
        })
    
    return {"data": trend_data}


@router.get("/hotspots")
async def get_hotspots_analysis(
    days: int = Query(7, ge=1, le=30),
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """热点分析：统计热门关键词和高互动文章"""
    cutoff = now_bjt() - timedelta(days=days)
    
    # 热门关键词统计
    keyword_query = select(
        Article.keyword,
        func.count(Article.id).label('count'),
        func.sum(Article.likes + Article.comments + Article.shares).label('engagement')
    ).where(
        Article.created_at >= cutoff
    ).group_by(Article.keyword).order_by(func.count(Article.id).desc()).limit(limit)
    
    result = await db.execute(keyword_query)
    keywords = []
    for row in result.all():
        keywords.append({
            "keyword": row.keyword,
            "count": row.count,
            "engagement": row.engagement or 0
        })
    
    # 高互动文章Top10
    hot_articles_query = select(Article).where(
        Article.created_at >= cutoff
    ).order_by(
        (Article.likes + Article.comments + Article.shares).desc()
    ).limit(10)
    
    result = await db.execute(hot_articles_query)
    articles = result.scalars().all()
    
    hot_articles = []
    for article in articles:
        hot_articles.append({
            "id": article.id,
            "platform": article.platform,
            "content": article.content[:100] + "..." if len(article.content) > 100 else article.content,
            "keyword": article.keyword,
            "engagement": article.likes + article.comments + article.shares,
            "likes": article.likes,
            "comments": article.comments,
            "shares": article.shares,
            "publish_time": article.publish_time
        })
    
    return {
        "keywords": keywords,
        "hot_articles": hot_articles
    }


@router.get("/platform-comparison")
async def get_platform_comparison(
    days: int = Query(7, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """平台对比分析"""
    cutoff = now_bjt() - timedelta(days=days)
    
    query = select(
        Article.platform,
        func.count(Article.id).label('count'),
        func.avg(Article.likes).label('avg_likes'),
        func.avg(Article.comments).label('avg_comments'),
        func.avg(Article.shares).label('avg_shares'),
        func.sum(func.cast(Article.ai_passed, Integer)).label('positive_count')
    ).where(
        Article.created_at >= cutoff
    ).group_by(Article.platform)
    
    result = await db.execute(query)
    platforms = []
    for row in result.all():
        platforms.append({
            "platform": row.platform,
            "count": row.count,
            "avg_likes": round(float(row.avg_likes or 0), 2),
            "avg_comments": round(float(row.avg_comments or 0), 2),
            "avg_shares": round(float(row.avg_shares or 0), 2),
            "positive_count": row.positive_count or 0,
            "positive_rate": round((row.positive_count or 0) / row.count * 100, 2) if row.count > 0 else 0
        })
    
    return {"platforms": platforms}


@router.get("/geo")
async def get_geo_distribution(
    limit: int = Query(200, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """全局态势地图数据：把事件标题/摘要里的地名映射到经纬度。

    不依赖外部地图服务，坐标来自 utils/geo_utils.py 内置的省市字典；
    没有地理线索的事件不会凭空造点，避免出现假位置。
    """
    from models.event import Event
    from utils.geo_utils import GeoUtils

    locations = getattr(GeoUtils, "IP_LOCATION_MAP", {}) or {}
    extract = getattr(GeoUtils, "extract_location_from_text", None)

    def locate(text: str):
        if callable(extract):
            try:
                found = extract(text)
                if isinstance(found, str) and found in locations:
                    return found, locations[found]
                if isinstance(found, (tuple, list)) and len(found) == 2:
                    return str(found[0]), found[1]
            except Exception:
                pass
        for name, coord in locations.items():
            if name and name in (text or ""):
                return name, coord
        return None

    result = await db.execute(select(Event).order_by(desc(Event.id)).limit(limit))
    events = result.scalars().all()
    points = []
    for event in events:
        text = f"{event.title or ''} {event.summary or ''} {event.category or ''}"
        found = locate(text)
        if not found:
            continue
        name, coord = found
        try:
            lng, lat = float(coord[0]), float(coord[1])
        except (TypeError, ValueError, IndexError):
            continue
        risk = getattr(event.risk_level, "value", event.risk_level)
        points.append({
            "id": event.id,
            "title": event.title,
            "lat": lat,
            "lng": lng,
            "location": name,
            "risk_level": risk or "low",
            "heat_score": float(event.heat_score or 0),
            "article_count": int(event.article_count or 0),
            "credibility_score": int(event.credibility_score or 0),
            "status": getattr(event.status, "value", event.status),
        })
    return {
        "success": True,
        "data": {
            "points": points,
            "summary": {
                "total": len(points),
                "provinces": len({p["location"] for p in points}),
                "high_risk": sum(1 for p in points if p["risk_level"] in ("high", "critical")),
                "events_scanned": len(events),
            },
        },
    }
