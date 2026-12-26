from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from models.user import User
from models.crawler_job import CrawlerJob
from auth.dependencies import require_admin
from database import get_db
from services.crawler_service import trigger_crawl, get_status
from schemas import CrawlerTriggerRequest, CrawlerStatusResponse
from config import get_settings

router = APIRouter(prefix="/api/crawler", tags=["crawler"])
settings = get_settings()


@router.post("/trigger", response_model=CrawlerStatusResponse)
async def trigger(
    body: CrawlerTriggerRequest,
    _: User = Depends(require_admin),
):
    started = trigger_crawl(body.keyword, body.platform, body.max_results, settings, body.interactive_mode)
    if not started:
        raise HTTPException(status_code=409, detail="Crawler is already running")
    return CrawlerStatusResponse(running=True, **{k: v for k, v in get_status().items() if k != "running"})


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
