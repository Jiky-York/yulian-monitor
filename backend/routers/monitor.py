"""热点流量阈值监控接口：查看状态、手工检查、启停与运行时调参。"""
import asyncio
import json
import logging
from datetime import timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import desc, func, select

from auth.dependencies import get_current_user, require_admin
from config import get_settings
from database import AsyncSessionLocal
from models.article import Article
from models.event import Event
from models.user import User
from services import hotspot_monitor_service as monitor
from utils.datetime_utils import now_bjt

try:
    from services import metrics_service
except Exception:  # 指标模块不可用时退化为 {}，不影响数据流监控
    metrics_service = None

logger = logging.getLogger("MonitoringCrawler")
router = APIRouter(prefix="/api/monitor", tags=["monitor"])


class MonitorConfig(BaseModel):
    enabled: Optional[bool] = None
    interval_minutes: Optional[int] = None
    threshold: Optional[float] = None
    max_triggers: Optional[int] = None
    cooldown_minutes: Optional[int] = None
    keywords: Optional[List[str]] = None


@router.get("/status")
def status(_: User = Depends(get_current_user)):
    return {"success": True, "data": monitor.get_status()}


@router.get("/topics")
def topics(_: User = Depends(get_current_user)):
    return {"success": True, "data": {"items": monitor.get_topics()}}


@router.post("/check")
def check(_: User = Depends(require_admin)):
    """立即执行一轮轻量 HTTP 流量探测（可能触发采集）。"""
    return {"success": True, "data": monitor.check_once(force=True)}


@router.post("/start")
def start(_: User = Depends(require_admin)):
    ok = monitor.start_monitor()
    return {"success": ok, "data": monitor.get_status()}


@router.post("/stop")
def stop(_: User = Depends(require_admin)):
    monitor.stop_monitor()
    return {"success": True, "data": monitor.get_status()}


@router.patch("/config")
def config(body: MonitorConfig, _: User = Depends(require_admin)):
    payload: Dict[str, Any] = body.model_dump(exclude_unset=True)
    return {"success": True, "data": monitor.update_config(**payload)}


# ── 数据流实时监控：定时更新 / 高热事件超阈值自动转实时更新 ──────────────────
def _enum_value(value: Any) -> Any:
    return getattr(value, "value", value)


async def _stream_snapshot() -> Dict[str, Any]:
    """一次真实库查询的数据流快照：SSE 推送与降级轮询共用同一份数据。"""
    cfg = get_settings()
    # 新增量以常规定时轮询间隔为窗口，避免实时模式下窗口被缩短
    interval = cfg.stream_poll_interval
    cutoff = now_bjt() - timedelta(seconds=interval)

    async with AsyncSessionLocal() as db:
        articles = (await db.execute(select(func.count(Article.id)))).scalar() or 0
        events = (await db.execute(select(func.count(Event.id)))).scalar() or 0
        new_articles = (
            await db.execute(
                select(func.count(Article.id)).where(Article.created_at >= cutoff)
            )
        ).scalar() or 0
        new_events = (
            await db.execute(
                select(func.count(Event.id)).where(Event.created_at >= cutoff)
            )
        ).scalar() or 0

        hot_rows = (
            await db.execute(
                select(
                    Event.id,
                    Event.title,
                    Event.category,
                    Event.heat_score,
                    Event.risk_level,
                )
                .where(
                    Event.heat_score >= cfg.stream_hot_threshold,
                    Event.created_at >= now_bjt() - timedelta(minutes=cfg.stream_hot_window_minutes),
                )
                .order_by(desc(Event.heat_score))
                .limit(5)
            )
        ).all()
        hot_events: List[Dict[str, Any]] = [
            {
                "id": row.id,
                "title": row.title,
                "category": row.category,
                "heat_score": row.heat_score,
                "risk_level": _enum_value(row.risk_level),
            }
            for row in hot_rows
        ]

        category_rows = (
            await db.execute(
                select(Event.category, func.count(Event.id).label("count"))
                .group_by(Event.category)
                .order_by(func.count(Event.id).desc(), Event.category)
                .limit(5)
            )
        ).all()
        top_categories: List[Dict[str, Any]] = [
            {
                "category": row.category,
                "name": row.category,
                "count": row.count,
            }
            for row in category_rows
        ]

    metrics: Dict[str, Any] = {}
    if metrics_service is not None:
        try:
            metrics = metrics_service.get_metrics()["summary"] or {}
        except Exception as exc:
            logger.warning("[StreamMonitor] 指标读取失败: %s", exc)

    mode = "realtime" if hot_events else "polling"
    return {
        "articles": articles,
        "events": events,
        "new_articles": new_articles,
        "new_events": new_events,
        "hot_events": hot_events,
        "mode": mode,
        "interval_seconds": (
            cfg.stream_realtime_interval if mode == "realtime" else cfg.stream_poll_interval
        ),
        "threshold": cfg.stream_hot_threshold,
        "generated_at": now_bjt().isoformat(),
        "poll_interval": cfg.stream_poll_interval,
        "realtime_interval": cfg.stream_realtime_interval,
        "top_categories": top_categories,
        "metrics": metrics,
    }


@router.get("/stream")
async def stream(request: Request, _: User = Depends(get_current_user)):
    """SSE 数据流：常规定时推送，出现超阈值高热事件时自动切换为实时推送。"""

    async def event_stream():
        while True:
            if await request.is_disconnected():
                return
            wait_seconds = get_settings().stream_realtime_interval
            try:
                snapshot = await _stream_snapshot()
                yield "data: " + json.dumps(snapshot, ensure_ascii=False, default=str) + "\n\n"
                wait_seconds = snapshot["interval_seconds"]
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning("[StreamMonitor] 快照生成失败: %s", exc)
                payload = {"message": str(exc), "type": type(exc).__name__}
                yield "event: error\ndata: " + json.dumps(payload, ensure_ascii=False) + "\n\n"
                # 出错后短暂等待再重试，不让连接直接断开
                wait_seconds = min(1, get_settings().stream_realtime_interval)
            try:
                await asyncio.sleep(wait_seconds)
            except asyncio.CancelledError:
                return

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/stream-status")
async def stream_status(_: User = Depends(get_current_user)):
    """流式不可用时的降级轮询：返回与 SSE 完全相同结构的单次快照。"""
    return {"success": True, "data": await _stream_snapshot()}
