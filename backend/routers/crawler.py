import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from models.user import User
from models.crawler_job import CrawlerJob
from auth.dependencies import get_current_user, require_admin
from database import get_db
from services.crawler_service import trigger_crawl, trigger_batch, get_status, get_pool_status
from schemas import CrawlerTriggerRequest, CrawlerStatusResponse
from config import get_settings

logger = logging.getLogger("MonitoringCrawler")
router = APIRouter(prefix="/api/crawler", tags=["crawler"])
settings = get_settings()


class CrawlerBatchRequest(BaseModel):
    keywords: list[str]
    platform: str = "all"
    max_results: int = Field(20, ge=1, le=200)


class PublicSyncRequest(BaseModel):
    official_limit: Optional[int] = Field(None, ge=1, le=5000)
    opinion_limit: Optional[int] = Field(None, ge=1, le=5000)


def _public_sync_error_data(reason: str) -> dict:
    """同步异常时仍返回与正常结果同形状的 data，避免前端拿到 500。"""
    return {
        "skipped": False, "collected": 0, "saved": 0, "duplicates": 0,
        "passed": 0, "filtered": 0, "topics": 0, "errors": [reason],
        "duration_seconds": 0.0,
    }


def _empty_metrics() -> dict:
    """指标模块不可用时的同形状空结构，避免接口 500 或前端白屏。"""
    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "window_minutes": 60,
        "uptime_seconds": 0,
        "summary": {
            "requests": 0, "success": 0, "success_rate": 0.0, "items": 0,
            "avg_ms": 0.0, "tasks": 0, "articles_saved": 0,
            "duplicates_skipped": 0, "ai_passed": 0,
        },
        "sources": [], "recent_jobs": [], "throughput": [], "pool": {},
    }


@router.post("/trigger", response_model=CrawlerStatusResponse)
async def trigger(
    body: CrawlerTriggerRequest,
    _: User = Depends(require_admin),
):
    started = trigger_crawl(body.keyword, body.platform, body.max_results, settings, body.interactive_mode)
    if not started:
        raise HTTPException(status_code=409, detail="Crawler is already running")
    return CrawlerStatusResponse(running=True, **{k: v for k, v in get_status().items() if k != "running"})


@router.post("/batch")
async def batch(body: CrawlerBatchRequest, _: User = Depends(require_admin)):
    """批量关键词×平台提交；返回实际进入任务池的任务 id 列表。"""
    task_ids = trigger_batch(body.keywords, body.platform, body.max_results, settings)
    return {"success": True, "data": {"submitted": task_ids, "count": len(task_ids),
                                      "pool": get_pool_status()}}


@router.post("/public-sync")
async def public_sync(body: Optional[PublicSyncRequest] = None,
                      _: User = Depends(require_admin)):
    """手动同步真实公开数据源；阻塞耗时任务放到线程池执行，不占用事件循环。"""
    try:
        from services.public_sync_service import sync_public_sources
        official_limit = body.official_limit if body else None
        opinion_limit = body.opinion_limit if body else None
        data = await run_in_threadpool(sync_public_sources, official_limit, opinion_limit)
    except Exception as exc:
        logger.warning("[CrawlerRouter] 公开数据源同步失败: %s", exc)
        data = _public_sync_error_data("公开数据源同步失败 %s: %s" % (type(exc).__name__, exc))
    return {"success": True, "data": data}


@router.get("/pool")
async def pool_status(_: User = Depends(require_admin)):
    """并发任务池快照。"""
    return get_pool_status()


@router.get("/metrics")
async def metrics(_: User = Depends(get_current_user)):
    """近 60 分钟真实采集指标；指标模块缺失或异常时返回空结构。"""
    try:
        from services import metrics_service
        data = metrics_service.get_metrics()
    except Exception as exc:
        logger.warning("[CrawlerRouter] 指标读取失败，返回空指标: %s", exc)
        data = _empty_metrics()
    return {"success": True, "data": data}


@router.get("/status", response_model=CrawlerStatusResponse)
async def status(_: User = Depends(require_admin)):
    return CrawlerStatusResponse(**get_status())


@router.get("/jobs")
async def list_jobs(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status: str = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    """获取爬虫任务历史列表"""
    query = select(CrawlerJob).order_by(desc(CrawlerJob.created_at))
    
    if status:
        query = query.where(CrawlerJob.status == status)
    
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    jobs = result.scalars().all()
    
    # 统计总数
    count_query = select(CrawlerJob)
    if status:
        count_query = count_query.where(CrawlerJob.status == status)
    from sqlalchemy import func
    total_result = await db.execute(select(func.count()).select_from(count_query.subquery()))
    total = total_result.scalar()
    
    return {
        "success": True,
        "data": {
            "items": [
                {
                    "id": job.id,
                    "keyword": job.keyword,
                    "platform": job.platform,
                    "status": job.status.value,
                    "articles_collected": job.articles_collected,
                    "articles_passed": job.articles_passed,
                    "articles_filtered": job.articles_filtered,
                    "quality_score": round(job.quality_score, 1) if job.quality_score else 0,
                    "duration_seconds": job.duration_seconds,
                    "error_message": job.error_message,
                    "created_at": job.created_at,
                    "started_at": job.started_at,
                    "completed_at": job.completed_at,
                }
                for job in jobs
            ],
            "total": total,
            "skip": skip,
            "limit": limit
        }
    }


@router.get("/jobs/statistics")
async def job_statistics(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    """获取爬虫任务统计信息"""
    from sqlalchemy import func
    
    # 总任务数
    total_result = await db.execute(select(func.count(CrawlerJob.id)))
    total = total_result.scalar() or 0
    
    # 各状态任务数
    status_result = await db.execute(
        select(CrawlerJob.status, func.count(CrawlerJob.id))
        .group_by(CrawlerJob.status)
    )
    status_counts = {status.value: count for status, count in status_result.all()}
    
    # 总采集文章数
    articles_result = await db.execute(
        select(func.sum(CrawlerJob.articles_collected))
    )
    total_articles = articles_result.scalar() or 0
    
    # 平均质量分数
    quality_result = await db.execute(
        select(func.avg(CrawlerJob.quality_score))
        .where(CrawlerJob.status == "completed")
    )
    avg_quality = quality_result.scalar() or 0
    
    return {
        "success": True,
        "data": {
            "total_jobs": total,
            "status_breakdown": status_counts,
            "total_articles_collected": total_articles,
            "average_quality_score": round(avg_quality, 1) if avg_quality else 0,
        }
    }
