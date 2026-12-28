from fastapi import APIRouter, Depends, Query, HTTPException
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
    scope: str = Query("global"),
    limit: int = Query(1000, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """全局态势地图数据：按真实坐标线索给事件落点，并区分境内/境外。

    坐标只来自两处：GeoUtils 省市字典命中的中文地名，或官方源文章正文里的
    「经纬度 lon,lat」字段。没有坐标的事件只计入数量，绝不凭空造点。
    scope=china 只返回境内落点，scope=global 返回全部；落点按热度降序最多 800 个。
    """
    import re
    from models.event import Event, EventArticle
    from utils.geo_utils import GeoUtils

    if scope not in ("china", "global"):
        raise HTTPException(status_code=400, detail="scope 只支持 china / global")

    provinces = getattr(GeoUtils, "PROVINCE_COORDINATES", {}) or {}
    locations = getattr(GeoUtils, "IP_LOCATION_MAP", {}) or {}
    extract = getattr(GeoUtils, "extract_locations_from_text", None)

    def locate(text: str):
        if callable(extract):
            try:
                found = extract(text, 1)
                if found and found[0] in locations:
                    return found[0], locations[found[0]]
            except Exception:
                pass
        for name, coord in locations.items():
            if name and name in (text or ""):
                return name, coord
        return None

    def nearest_province(lng, lat):
        best, distance = "", 10 ** 9
        for name, coord in provinces.items():
            try:
                d = (float(coord[0]) - lng) ** 2 + (float(coord[1]) - lat) ** 2
            except (TypeError, ValueError, IndexError):
                continue
            if d < distance:
                best, distance = name, d
        return best if distance <= 36 else "中国境内"

    # 官方结构化源（USGS/EONET）文章正文里带真实经纬度，一次 join 取出
    coord_map: Dict[int, tuple] = {}
    coord_re = re.compile(r"经纬度\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
    try:
        rows = await db.execute(
            select(EventArticle.event_id, Article.content)
            .join(Article, Article.id == EventArticle.article_id).limit(20000)
        )
        for event_id, content in rows.all():
            if event_id in coord_map or not content:
                continue
            found = coord_re.search(str(content))
            if found:
                try:
                    coord_map[int(event_id)] = (float(found.group(1)), float(found.group(2)))
                except (TypeError, ValueError):
                    continue
    except Exception:
        pass

    result = await db.execute(select(Event).order_by(desc(Event.id)).limit(limit))
    events = result.scalars().all()
    events_total = (await db.execute(select(func.count(Event.id)))).scalar() or 0

    points = []
    for event in events:
        position = coord_map.get(event.id)
        if position is None:
            found = locate(f"{event.title or ''} {event.summary or ''} {event.category or ''}")
            if found:
                position = found[1]
        if position is None:
            continue
        try:
            lng, lat = float(position[0]), float(position[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            continue
        kind = "domestic" if 73 <= lng <= 136 and 16 <= lat <= 55 else "overseas"
        if scope == "china" and kind != "domestic":
            continue
        location = nearest_province(lng, lat) if kind == "domestic" else "境外落点"
        risk = getattr(event.risk_level, "value", event.risk_level)
        points.append({
            "id": event.id,
            "title": event.title,
            "lat": lat,
            "lng": lng,
            "location": location,
            "scope": kind,
            "image_url": getattr(event, "image_url", None),
            "category": event.category,
            "time": event.first_seen_at.isoformat() if event.first_seen_at else "",
            "risk_level": risk or "low",
            "heat_score": float(event.heat_score or 0),
            "article_count": int(event.article_count or 0),
            "credibility_score": int(event.credibility_score or 0),
            "status": getattr(event.status, "value", event.status),
        })

    risk_rank = {"critical": 3, "high": 2, "medium": 1, "low": 0}
    points.sort(key=lambda p: (p["heat_score"], risk_rank.get(p["risk_level"], 0), p["id"]),
                reverse=True)
    points = points[:800]

    return {
        "success": True,
        "data": {
            "points": points,
            "summary": {
                "total": len(points),
                "domestic": sum(1 for p in points if p["scope"] == "domestic"),
                "overseas": sum(1 for p in points if p["scope"] == "overseas"),
                "provinces": len({p["location"] for p in points
                                  if p["scope"] == "domestic" and p["location"] != "中国境内"}),
                "high_risk": sum(1 for p in points if p["risk_level"] in ("high", "critical")),
                "events_scanned": len(events),
                "events_total": int(events_total),
            },
        },
    }


@router.get("/timeline")
async def get_event_timeline(
    hours: int = Query(168, ge=1, le=720),
    buckets: int = Query(24, ge=2, le=96),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """态势动态推演：按时间分桶返回真实事件与其真实经纬度。

    坐标只来自两处：GeoUtils 省市字典命中的中文地名，或官方源文章正文里的
    「经纬度 lon,lat」字段。没有坐标的事件只计入数量，绝不凭空造点。
    """
    import re
    from datetime import datetime, timezone
    from models.event import Event, EventArticle
    from utils.geo_utils import GeoUtils

    end = now_bjt()
    start = end - timedelta(hours=hours)
    span = (end - start) / buckets
    result = await db.execute(
        select(Event).where(Event.first_seen_at >= start)
        .order_by(Event.first_seen_at).limit(10000)
    )
    events = result.scalars().all()

    # 官方结构化源（USGS/EONET）文章正文里带真实经纬度，一次 join 取出
    coord_map: Dict[int, tuple] = {}
    try:
        rows = await db.execute(
            select(EventArticle.event_id, Article.content)
            .join(Article, Article.id == EventArticle.article_id)
        )
        coord_re = re.compile(r"经纬度\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
        for event_id, content in rows.all():
            if event_id in coord_map or not content:
                continue
            found = coord_re.search(str(content))
            if found:
                try:
                    coord_map[int(event_id)] = (float(found.group(1)), float(found.group(2)))
                except (TypeError, ValueError):
                    continue
    except Exception:
        pass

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

    out = []
    for index in range(buckets):
        bucket_start = start + span * index
        out.append({
            "index": index,
            "start": bucket_start.isoformat(),
            "end": (bucket_start + span).isoformat(),
            "label": bucket_start.strftime("%m-%d %H时"),
            "count": 0, "high_risk": 0, "points": [],
        })

    point_cap = 300
    located = 0
    for event in events:
        seen = event.first_seen_at
        if seen is None:
            continue
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=timezone.utc)
        index = int((seen - start) / span)
        if index < 0 or index >= buckets:
            continue
        bucket = out[index]
        bucket["count"] += 1
        risk = getattr(event.risk_level, "value", event.risk_level) or "low"
        if risk in ("high", "critical"):
            bucket["high_risk"] += 1
        position = coord_map.get(event.id)
        name = "经纬度落点"
        if position is None:
            found = locate(f"{event.title or ''} {event.summary or ''} {event.category or ''}")
            if found:
                name, position = found
        if position is None or len(bucket["points"]) >= point_cap:
            continue
        try:
            lng, lat = float(position[0]), float(position[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            continue
        bucket["points"].append({
            "id": event.id,
            "title": event.title,
            "lat": lat, "lng": lng,
            "location": name,
            "risk_level": risk,
            "heat_score": float(event.heat_score or 0),
        })
        located += 1

    return {
        "success": True,
        "data": {
            "range": {"start": start.isoformat(), "end": end.isoformat()},
            "buckets": out, "total": len(events),
            "located": located, "point_cap": point_cap,
        },
    }


_DIFFUSION_WORDS = (
    "地震", "速报", "震级", "余震", "山火", "火山", "暴雨", "风暴", "海冰", "灾情",
    "舆情", "热议", "关注", "讨论", "洪水", "内涝", "台风", "滑坡", "泥石流", "预警",
)


@router.get("/diffusion")
async def get_event_diffusion(
    event_id: int = Query(None),
    steps: int = Query(12, ge=2, le=36),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """事件扩散推演：以某个真实事件为起点，按时间切片回放同类真实信号的地理扩散。

    起点经纬度来自该事件关联文章正文里的真实「经纬度」字段（或标题/摘要里的中文省市），
    每一步的落点都是同类真实事件及其真实坐标与真实时间，距离由球面公式计算；
    没有真实落点时不构造扩散路径。
    """
    import math
    import re
    from datetime import datetime, timezone
    from models.event import Event, EventArticle
    from utils.geo_utils import GeoUtils

    provinces = getattr(GeoUtils, "PROVINCE_COORDINATES", {}) or {}
    locations = getattr(GeoUtils, "IP_LOCATION_MAP", {}) or {}
    coord_re = re.compile(r"经纬度\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")

    def aware(value):
        if value is None:
            return None
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)

    def nearest_province(lng, lat):
        if not (70 <= lng <= 140 and 15 <= lat <= 56):
            return "境外落点"
        best, distance = "", 10 ** 9
        for name, coord in provinces.items():
            try:
                d = (float(coord[0]) - lng) ** 2 + (float(coord[1]) - lat) ** 2
            except (TypeError, ValueError, IndexError):
                continue
            if d < distance:
                best, distance = name, d
        return best if distance <= 36 else "境外落点"

    def haversine(lng1, lat1, lng2, lat2):
        radius = 6371.0
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dp, dl = p2 - p1, math.radians(lng2 - lng1)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return round(2 * radius * math.asin(min(1.0, math.sqrt(a))), 1)

    candidates = (await db.execute(
        select(Event).order_by(desc(Event.heat_score), desc(Event.id)).limit(60)
    )).scalars().all()
    target = None
    if event_id is not None:
        target = (await db.execute(select(Event).where(Event.id == event_id))).scalar_one_or_none()
        if target is not None and all(e.id != target.id for e in candidates):
            candidates = [target] + list(candidates)[:19]
    if target is None:
        target = candidates[0] if candidates else None

    empty = {
        "success": True,
        "data": {"event": None, "steps": [], "events": [], "total_points": 0,
                 "total_provinces": 0, "range": {"start": "", "end": ""}},
    }
    if target is None:
        return empty

    # 所有事件关联文章的真实经纬度，一次 join 取出（避免逐事件查询）
    coords: Dict[int, tuple] = {}
    try:
        rows = await db.execute(
            select(EventArticle.event_id, Article.content)
            .join(Article, Article.id == EventArticle.article_id).limit(20000)
        )
        for eid, content in rows.all():
            if eid in coords or not content:
                continue
            found = coord_re.search(str(content))
            if found:
                try:
                    coords[int(eid)] = (float(found.group(1)), float(found.group(2)))
                except (TypeError, ValueError):
                    continue
    except Exception:
        pass

    # 选择器与默认起点都要覆盖「带真实落点」的事件，而不是只有高热舆情话题
    if coords:
        sample_ids = list(coords.keys())[:40]
        try:
            located_events = (await db.execute(
                select(Event).where(Event.id.in_(sample_ids))
            )).scalars().all()
            known = {e.id for e in candidates}
            candidates = list(candidates) + [e for e in located_events if e.id not in known]
        except Exception:
            pass

    # 未指定事件时，优先选一个带真实经纬度落点的事件作为扩散起点
    if event_id is None and target is not None and target.id not in coords:
        target = next((e for e in candidates if e.id in coords), target)

    origin = coords.get(target.id)
    origin_province = ""
    if origin is None:
        text = f"{target.title or ''} {target.summary or ''}"
        for name, coord in locations.items():
            if name and name in text:
                try:
                    origin = (float(coord[0]), float(coord[1]))
                    origin_province = name
                except (TypeError, ValueError, IndexError):
                    origin = None
                break
    else:
        origin_province = nearest_province(origin[0], origin[1])

    origin_time = aware(target.first_seen_at) or now_bjt()
    related = (await db.execute(
        select(Event).where(
            Event.category == target.category,
            Event.first_seen_at >= origin_time - timedelta(hours=1),
        ).order_by(Event.first_seen_at).limit(5000)
    )).scalars().all()

    points = []
    for event in related:
        position = coords.get(event.id)
        timestamp = aware(event.first_seen_at)
        if position is None or timestamp is None:
            continue
        lng, lat = position
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            continue
        points.append({
            "id": event.id,
            "title": event.title,
            "lat": lat, "lng": lng,
            "province": nearest_province(lng, lat),
            "heat_score": float(event.heat_score or 0),
            "time": timestamp.isoformat(),
            "distance_km": haversine(origin[0], origin[1], lng, lat) if origin else 0.0,
            "_ts": timestamp,
        })

    keywords = [word for word in _DIFFUSION_WORDS
                if word in f"{target.title or ''} {target.summary or ''} {target.category or ''}"]
    out = []
    if points:
        start = min(p["_ts"] for p in points)
        end = max(p["_ts"] for p in points)
        span = (end - start) or timedelta(minutes=1)
        for index in range(steps):
            left = start + span * index / steps
            right = start + span * (index + 1) / steps
            bucket = [p for p in points if left <= p["_ts"] < right] if index < steps - 1 \
                else [p for p in points if left <= p["_ts"] <= right]
            clean = [{k: v for k, v in p.items() if k != "_ts"} for p in bucket[:40]]
            out.append({
                "index": index,
                "start": left.isoformat(), "end": right.isoformat(),
                "label": left.strftime("%m-%d %H时"),
                "count": len(bucket), "points": clean,
                "max_distance_km": max((p["distance_km"] for p in bucket), default=0.0),
                "keywords": keywords,
            })
        time_range = {"start": start.isoformat(), "end": end.isoformat()}
    else:
        time_range = {"start": "", "end": ""}

    selector = list(candidates[:12])
    for event in candidates:
        if event.id in coords and all(e.id != event.id for e in selector):
            selector.append(event)
        if len(selector) >= 20:
            break
    visible = [{
        "id": e.id, "title": e.title, "category": e.category,
        "heat_score": float(e.heat_score or 0),
        "province": nearest_province(*coords[e.id]) if e.id in coords else "",
    } for e in selector]

    return {
        "success": True,
        "data": {
            "event": {
                "id": target.id, "title": target.title,
                "category": target.category,
                "heat_score": float(target.heat_score or 0),
                "origin": {
                    "lng": origin[0] if origin else None,
                    "lat": origin[1] if origin else None,
                    "province": origin_province,
                },
                "time": origin_time.isoformat(),
            },
            "steps": out,
            "events": visible,
            "total_points": len(points),
            "total_provinces": len({p["province"] for p in points if p["province"] != "境外落点"}),
            "range": time_range,
        },
    }
