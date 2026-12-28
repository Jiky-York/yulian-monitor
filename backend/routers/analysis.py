from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, Integer, desc
from datetime import timedelta
from database import get_db
from models.article import Article
from models.user import User
from auth.dependencies import get_current_user
from typing import Dict, List
from urllib.parse import urlparse
from utils.datetime_utils import now_bjt

router = APIRouter(prefix="/api/analysis", tags=["analysis"])

# 历史种子数据里的占位域名不是可访问的原文，不能作为「一键查看原文」入口
_PLACEHOLDER_HOSTS = ("example.invalid", "example.com", "example.org", "example.net")


def _real_source_url(value: object) -> str:
    url = str(value or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.netloc in _PLACEHOLDER_HOSTS:
        return ""
    return url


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

    坐标线索只来自三处：官方源文章正文的「经纬度 lon,lat」、事件标题/摘要里的
    中文地名、关联文章正文里的中文地名（GeoUtils 省市字典）。全库扫描，没有
    坐标线索的事件只计入数量，绝不凭空造点。境内/境外用真实省级边界判定，
    不再用宽松外接矩形把日本、印度等邻国误标成境内。
    scope=china 只返回境内落点，scope=global 返回全部；limit 为最多返回落点数。
    """
    import json
    import re
    from functools import lru_cache
    from pathlib import Path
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

    @lru_cache(maxsize=1)
    def china_rings():
        """读取前端复用的真实省级边界（精确到四位小数），返回带外接矩形的环。"""
        path = Path(__file__).resolve().parents[2] / "frontend" / "src" / "assets" / "china.geo.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        rings = []
        for feature in payload.get("features") or []:
            geometry = feature.get("geometry") or {}
            coords = geometry.get("coordinates") or []
            polys = coords if geometry.get("type") == "MultiPolygon" else [coords]
            for polygon in polys:
                for ring in polygon:
                    if len(ring) < 4:
                        continue
                    xs = [point[0] for point in ring]
                    ys = [point[1] for point in ring]
                    rings.append((min(xs), max(xs), min(ys), max(ys), ring))
        return rings

    @lru_cache(maxsize=20000)
    def is_domestic(lng: float, lat: float) -> bool:
        rings = china_rings()
        if not rings:
            return 73 <= lng <= 136 and 16 <= lat <= 55
        for min_x, max_x, min_y, max_y, ring in rings:
            if not (min_x <= lng <= max_x and min_y <= lat <= max_y):
                continue
            inside = False
            j = len(ring) - 1
            for i in range(len(ring)):
                xi, yi = ring[i][0], ring[i][1]
                xj, yj = ring[j][0], ring[j][1]
                if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                    inside = not inside
                j = i
            if inside:
                return True
        return False

    # 一次 join 取全库关联文章：官方源正文的真实经纬度 + 中文地名线索
    coord_map: Dict[int, tuple] = {}
    body_map: Dict[int, str] = {}
    url_map: Dict[int, str] = {}
    coord_re = re.compile(r"经纬度\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
    try:
        rows = await db.execute(
            select(EventArticle.event_id, Article.content, Article.source_url)
            .join(Article, Article.id == EventArticle.article_id).limit(20000)
        )
        for event_id, content, source_url in rows.all():
            if not content:
                continue
            eid, text = int(event_id), str(content)
            if source_url and eid not in url_map:
                real_url = _real_source_url(source_url)
                if real_url:
                    url_map[eid] = real_url
            if eid not in coord_map:
                found = coord_re.search(text)
                if found:
                    try:
                        coord_map[eid] = (float(found.group(1)), float(found.group(2)))
                    except (TypeError, ValueError):
                        pass
            if eid not in body_map:
                body_map[eid] = text[:600]
    except Exception:
        pass

    # 全库扫描：坐标线索可能落在老事件上，只取最新 N 个事件会把境内落点漏光
    result = await db.execute(select(Event).limit(20000))
    events = result.scalars().all()
    events_total = (await db.execute(select(func.count(Event.id)))).scalar() or 0

    points = []
    for event in events:
        position = coord_map.get(event.id)
        if position is None:
            text = f"{event.title or ''} {event.summary or ''} {event.category or ''} {body_map.get(event.id, '')}"
            found = locate(text)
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
        kind = "domestic" if is_domestic(lng, lat) else "overseas"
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
            "source_url": url_map.get(event.id, ""),
            "category": event.category,
            "time": event.first_seen_at.isoformat() if event.first_seen_at else "",
            "risk_level": risk or "low",
            "heat_score": float(event.heat_score or 0),
            "article_count": int(event.article_count or 0),
            "credibility_score": int(event.credibility_score or 0),
            "status": getattr(event.status, "value", event.status),
        })

    risk_rank = {"critical": 3, "high": 2, "medium": 1, "low": 0}
    order = lambda p: (p["heat_score"], risk_rank.get(p["risk_level"], 0), p["id"])
    # 境内落点数量远少于境外，先保证境内入图，再按热度/风险取境外补齐
    domestic_points = sorted((p for p in points if p["scope"] == "domestic"), key=order, reverse=True)
    overseas_points = sorted((p for p in points if p["scope"] == "overseas"), key=order, reverse=True)
    if scope == "china":
        points = domestic_points[:limit]
    else:
        points = domestic_points[:limit] + overseas_points[:max(0, limit - len(domestic_points))]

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
                "points_available": len(domestic_points) + len(overseas_points),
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


# ── 话题看板与话题扩散推演：不局限于灾害，全部取真实入库文章 ──────────
def _topic_time(value) -> str:
    """把入库的真实时间字符串规范成 YYYY-MM-DD HH:MM:SS；无法解析返回空串。"""
    raw = str(value or "").strip()
    if not raw:
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            from datetime import datetime as _dt
            return _dt.strptime(raw[:19], fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    try:
        from datetime import datetime as _dt, timezone as _tz
        dt = _dt.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(_tz.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return ""


async def _topic_rows(db: AsyncSession, limit: int) -> List[Dict]:
    """真实文章 -> (话题分类, 平台, 关键词, 时间, 互动量) 行，供看板/推演复用。"""
    from services.topic_service import classify_topic
    rows = await db.execute(select(Article).order_by(desc(Article.id)).limit(limit))
    out: List[Dict] = []
    for article in rows.scalars().all():
        keyword = str(article.keyword or "").strip()
        content = str(article.content or "")
        out.append({
            "topic": classify_topic(f"{keyword} {content}"),
            "platform": str(article.platform or "未标注"),
            "keyword": keyword or content[:24],
            "time": _topic_time(article.publish_time) or _topic_time(article.crawl_time)
                    or _topic_time(article.created_at),
            "heat": int(article.likes or 0) + int(article.comments or 0) + int(article.shares or 0),
            "url": str(article.source_url or ""),
        })
    return out


@router.get("/topic-board")
async def get_topic_board(
    limit: int = Query(1000, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """按确定性规则把真实热搜/速报分成中文话题，并给出真实平台、时间与互动量。"""
    from services.topic_service import TOPIC_CATEGORIES
    rows = await _topic_rows(db, limit)
    groups: Dict[str, Dict] = {}
    for row in rows:
        group = groups.setdefault(row["topic"], {
            "topic": row["topic"], "article_count": 0, "heat": 0,
            "platforms": set(), "samples": [], "first_seen": "", "last_seen": "",
        })
        group["article_count"] += 1
        group["heat"] += row["heat"]
        group["platforms"].add(row["platform"])
        if row["keyword"] and len(group["samples"]) < 4 and row["keyword"] not in group["samples"]:
            group["samples"].append(row["keyword"])
        if row["time"]:
            if not group["first_seen"] or row["time"] < group["first_seen"]:
                group["first_seen"] = row["time"]
            if not group["last_seen"] or row["time"] > group["last_seen"]:
                group["last_seen"] = row["time"]
    topics = [{
        "topic": g["topic"], "article_count": g["article_count"], "heat": g["heat"],
        "platforms": sorted(g["platforms"]), "samples": g["samples"],
        "first_seen": g["first_seen"], "last_seen": g["last_seen"],
    } for g in groups.values()]
    topics.sort(key=lambda t: (t["heat"], t["article_count"]), reverse=True)

    # 各平台热搜榜快照：来自真实 HTTP 探测的当轮命中，与入库文章分开计口径
    hotlist: List[Dict] = []
    checked_at = ""
    try:
        from services import hotspot_monitor_service as monitor
        state = monitor.get_status()
        checked_at = str(state.get("last_check") or "")
        for hit in monitor.get_topics():
            hotlist.append({
                "topic": hit.get("topic") or "综合话题",
                "platform": str(hit.get("platform") or "未标注"),
                "keyword": str(hit.get("keyword") or ""),
                "traffic_index": float(hit.get("traffic_index") or 0),
                "rank": int(hit.get("rank") or 0),
                "url": str(hit.get("url") or ""),
                "checked_at": checked_at,
            })
    except Exception:
        pass

    # 数据源入口：把当前真实启用的公开接口/榜单页汇总，便于一键查看原文
    from config import get_settings
    from crawler.http_sources import PLATFORM_HOME
    sources: List[Dict] = []
    for platform, url in PLATFORM_HOME.items():
        sources.append({"name": "%s热搜榜" % platform, "url": url, "kind": "热榜"})
    try:
        for item in get_settings().official_sources_list:
            if item.get("enabled") and item.get("url"):
                sources.append({"name": str(item.get("name") or "官方源"),
                                "url": str(item["url"]), "kind": "官方结构化源"})
    except Exception:
        pass
    return {
        "success": True,
        "data": {
            "topics": topics,
            "sources": sources,
            "hotlist": hotlist,
            "checked_at": checked_at,
            "categories": list(TOPIC_CATEGORIES),
            "articles_scanned": len(rows),
        },
    }


@router.get("/topic-diffusion")
async def get_topic_diffusion(
    topic: str = Query(""),
    steps: int = Query(12, ge=2, le=48),
    limit: int = Query(2000, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """某个话题的真实跨平台扩散：按真实发布时间切片，累计平台与互动量。

    不推测任何话题、平台和时间；时间切片边界由该话题真实最早/最晚时间等分得到。
    """
    from datetime import datetime as _dt, timedelta as _td
    rows = await _topic_rows(db, limit)
    counts = {row["topic"]: 0 for row in rows}
    for row in rows:
        counts[row["topic"]] = counts.get(row["topic"], 0) + 1
    selected = topic if topic in counts else (max(counts, key=counts.get) if counts else "")
    items = [r for r in rows if r["topic"] == selected and r["time"]]
    items.sort(key=lambda r: r["time"])
    if not items:
        return {"success": True, "data": {
            "topic": selected, "steps": [], "total_articles": 0,
            "platforms": [], "topics": sorted(counts), "range": {"start": "", "end": ""},
        }}
    start = _dt.strptime(items[0]["time"], "%Y-%m-%d %H:%M:%S")
    end = _dt.strptime(items[-1]["time"], "%Y-%m-%d %H:%M:%S")
    if end <= start:
        end = start + _td(minutes=1)
    span = (end - start) / steps
    seen_platforms: set = set()
    out: List[Dict] = []
    for i in range(steps):
        lo = start + span * i
        hi = start + span * (i + 1)
        slice_rows = [r for r in items
                      if lo <= _dt.strptime(r["time"], "%Y-%m-%d %H:%M:%S") < hi or
                      (i == steps - 1 and _dt.strptime(r["time"], "%Y-%m-%d %H:%M:%S") == end)]
        new_platforms = sorted({r["platform"] for r in slice_rows} - seen_platforms)
        seen_platforms.update(r["platform"] for r in slice_rows)
        keywords: List[str] = []
        for r in slice_rows:
            if r["keyword"] and r["keyword"] not in keywords:
                keywords.append(r["keyword"])
            if len(keywords) >= 3:
                break
        out.append({
            "index": i,
            "start": lo.strftime("%Y-%m-%d %H:%M:%S"),
            "end": hi.strftime("%Y-%m-%d %H:%M:%S"),
            "label": "%s ~ %s" % (lo.strftime("%m-%d %H:%M"), hi.strftime("%m-%d %H:%M")),
            "count": len(slice_rows),
            "heat": sum(r["heat"] for r in slice_rows),
            "new_platforms": new_platforms,
            "platforms": sorted(seen_platforms),
            "keywords": keywords,
        })
    return {
        "success": True,
        "data": {
            "topic": selected, "steps": out, "total_articles": len(items),
            "platforms": sorted(seen_platforms), "topics": sorted(counts),
            "range": {"start": items[0]["time"], "end": items[-1]["time"]},
        },
    }
