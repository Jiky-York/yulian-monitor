"""
爬虫任务记录服务

采集流程运行在独立线程中，无法复用 FastAPI 请求会话；本模块自建异步引擎，
把一次采集的聚合结果写入 crawler_jobs，供 /api/crawler/jobs 与统计接口展示。
只记录聚合指标与状态，不记录用户标识或文章原文（数据可用不可见）。
所有异常在模块内降级处理并返回 -1，绝不影响采集主流程。
"""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from models.crawler_job import CrawlerJob, CrawlerJobStatus
from utils.datetime_utils import now_bjt

logger = logging.getLogger("MonitoringCrawler")

# 状态值域见 models/crawler_job.py，这里额外兼容调用方常见的口语化取值
_STATUS_MAP: Dict[str, CrawlerJobStatus] = {
    item.value: item for item in CrawlerJobStatus
}
_STATUS_MAP.update({
    "success": CrawlerJobStatus.completed,
    "done": CrawlerJobStatus.completed,
    "ok": CrawlerJobStatus.completed,
    "error": CrawlerJobStatus.failed,
    "exception": CrawlerJobStatus.failed,
    "canceled": CrawlerJobStatus.cancelled,
})
_TERMINAL_STATUSES = (
    CrawlerJobStatus.completed,
    CrawlerJobStatus.failed,
    CrawlerJobStatus.cancelled,
)


def _run_sync(coro_factory):
    """同步上下文中执行异步逻辑；若已在事件循环内则换线程，避免 asyncio.run 报错"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(coro_factory())).result()


def _to_count(value: Any) -> int:
    """文章数等非负整数，容忍 None / 非法字符串"""
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _to_float(value: Any) -> float:
    """耗时/质量分的浮点转换，容忍 None / 非法字符串"""
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def _to_status(status: str) -> CrawlerJobStatus:
    """把状态字符串归一化为 CrawlerJobStatus 枚举，未知值降级为 failed"""
    key = str(status or "").strip().lower()
    if key in _STATUS_MAP:
        return _STATUS_MAP[key]
    logger.warning("[CrawlerJob] 未知任务状态 %r，按 failed 记录", status)
    return CrawlerJobStatus.failed


async def _async_record(db_url: str, payload: Dict[str, Any]) -> int:
    """自建引擎写入一条任务记录，返回 job id"""
    engine = create_async_engine(db_url, echo=False)
    Session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with Session() as session:
            now = now_bjt()
            duration = max(0, int(round(_to_float(payload["duration_seconds"]))))
            job = CrawlerJob(
                keyword=payload["keyword"],
                platform=payload["platform"],
                max_results=payload["max_results"],
                status=payload["status"],
                articles_collected=payload["articles_collected"],
                articles_passed=payload["articles_passed"],
                articles_filtered=payload["articles_filtered"],
                quality_score=payload["quality_score"],
                started_at=now - timedelta(seconds=duration),
                # 非终态任务没有完成时间
                completed_at=now if payload["status"] in _TERMINAL_STATUSES else None,
                duration_seconds=duration,
                error_message=payload["error_message"],
                job_metadata={"trigger_source": "crawler_service"},
            )
            session.add(job)
            await session.commit()
            return int(job.id)
    finally:
        await engine.dispose()


def record_job(
    db_url: str,
    *,
    keyword: str,
    platform: str,
    status: str,
    articles_collected: int = 0,
    articles_passed: int = 0,
    articles_filtered: int = 0,
    duration_seconds: float = 0,
    quality_score: float = 0,
    error_message: Optional[str] = None,
) -> int:
    """记录一次爬虫任务，返回 job id；失败只记日志并返回 -1，绝不外抛"""
    payload = {
        "keyword": str(keyword or "")[:128] or "未指定关键词",
        "platform": str(platform or "")[:32] or "unknown",
        "status": _to_status(status),
        "articles_collected": _to_count(articles_collected),
        "articles_passed": _to_count(articles_passed),
        "articles_filtered": _to_count(articles_filtered),
        "duration_seconds": duration_seconds,
        "quality_score": min(100.0, _to_float(quality_score)),
        "error_message": str(error_message)[:2000] if error_message else None,
        "max_results": 20,
    }
    try:
        if not db_url:
            logger.warning("[CrawlerJob] 未配置数据库地址，跳过任务记录")
            return -1
        job_id = _run_sync(lambda: _async_record(db_url, payload))
        logger.info(
            "[CrawlerJob] 已记录任务 id=%s, keyword=%s, platform=%s, status=%s, collected=%s",
            job_id, payload["keyword"], payload["platform"],
            payload["status"].value, payload["articles_collected"],
        )
        return job_id
    except Exception as exc:
        logger.error("[CrawlerJob] 记录爬虫任务失败：%s", exc, exc_info=True)
        return -1
