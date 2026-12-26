"""
定时爬取调度服务 - 支持单次、循环、定时等多种模式
"""
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.date import DateTrigger
from services.crawler_service import trigger_crawl
from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# 全局调度器
_scheduler: Optional[AsyncIOScheduler] = None
_jobs: Dict[str, Dict[str, Any]] = {}  # job_id -> job_info


def get_scheduler() -> AsyncIOScheduler:
    """获取或创建调度器"""
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler()
        _scheduler.start()
        logger.info("调度器已启动")
    return _scheduler


def stop_scheduler():
    """停止调度器"""
    global _scheduler
    if _scheduler:
        _scheduler.shutdown()
        _scheduler = None
        logger.info("调度器已停止")


class SchedulerService:
    """定时爬取调度服务"""
    
    @staticmethod
    def add_once_job(
        job_id: str,
        keyword: str,
        platform: str = "all",
        max_results: int = 10,
        run_date: Optional[datetime] = None,
        interactive_mode: bool = False
    ) -> bool:
        """
        添加单次任务
        
        Args:
            job_id: 任务ID
            keyword: 关键词
            platform: 平台
            max_results: 最大结果数
            run_date: 运行时间（None表示立即运行）
            interactive_mode: 是否交互模式
        """
        scheduler = get_scheduler()
        
        if job_id in _jobs:
            logger.warning(f"任务 {job_id} 已存在")
            return False
        
        trigger = DateTrigger(run_date=run_date or datetime.now())
        
        job = scheduler.add_job(
            func=lambda: trigger_crawl(keyword, platform, max_results, settings, interactive_mode),
            trigger=trigger,
            id=job_id,
            name=f"单次爬取: {keyword}",
            replace_existing=True
        )
        
        _jobs[job_id] = {
            "type": "once",
            "keyword": keyword,
            "platform": platform,
            "max_results": max_results,
            "run_date": run_date,
            "created_at": datetime.now(),
            "job": job
        }
        
        logger.info(f"已添加单次任务: {job_id}, 运行时间: {run_date}")
        return True
    
    @staticmethod
    def add_interval_job(
        job_id: str,
        keyword: str,
        platform: str = "all",
        max_results: int = 10,
        interval_minutes: int = 60,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        interactive_mode: bool = False
    ) -> bool:
        """
        添加循环任务
        
        Args:
            job_id: 任务ID
            keyword: 关键词
            platform: 平台
            max_results: 最大结果数
            interval_minutes: 间隔时间（分钟）
            start_date: 开始时间
            end_date: 结束时间
            interactive_mode: 是否交互模式
        """
        scheduler = get_scheduler()
        
        if job_id in _jobs:
            logger.warning(f"任务 {job_id} 已存在")
            return False
        
        trigger = IntervalTrigger(
            minutes=interval_minutes,
            start_date=start_date or datetime.now(),
            end_date=end_date
        )
        
        job = scheduler.add_job(
            func=lambda: trigger_crawl(keyword, platform, max_results, settings, interactive_mode),
            trigger=trigger,
            id=job_id,
            name=f"循环爬取: {keyword}",
            replace_existing=True
        )
        
        _jobs[job_id] = {
            "type": "interval",
            "keyword": keyword,
            "platform": platform,
            "max_results": max_results,
            "interval_minutes": interval_minutes,
            "start_date": start_date,
            "end_date": end_date,
            "created_at": datetime.now(),
            "job": job
        }
        
        logger.info(f"已添加循环任务: {job_id}, 间隔: {interval_minutes}分钟")
        return True
    
    @staticmethod
    def add_cron_job(
        job_id: str,
        keyword: str,
        platform: str = "all",
        max_results: int = 10,
        cron_expression: Optional[str] = None,
        hour: Optional[int] = None,
        minute: Optional[int] = 0,
        day_of_week: Optional[str] = None,
        interactive_mode: bool = False
    ) -> bool:
        """
        添加定时任务（Cron表达式）
        
        Args:
            job_id: 任务ID
            keyword: 关键词
            platform: 平台
            max_results: 最大结果数
            cron_expression: Cron表达式（如果提供，优先使用）
            hour: 小时（0-23）
            minute: 分钟（0-59）
            day_of_week: 星期（mon,tue,wed,thu,fri,sat,sun）
            interactive_mode: 是否交互模式
        """
        scheduler = get_scheduler()
        
        if job_id in _jobs:
            logger.warning(f"任务 {job_id} 已存在")
            return False
        
        if cron_expression:
            # 使用完整的Cron表达式
            trigger = CronTrigger.from_crontab(cron_expression)
        else:
            # 使用简化参数
            trigger = CronTrigger(
                hour=hour,
                minute=minute,
                day_of_week=day_of_week
            )
        
        job = scheduler.add_job(
            func=lambda: trigger_crawl(keyword, platform, max_results, settings, interactive_mode),
            trigger=trigger,
            id=job_id,
            name=f"定时爬取: {keyword}",
            replace_existing=True
        )
        
        _jobs[job_id] = {
            "type": "cron",
            "keyword": keyword,
            "platform": platform,
            "max_results": max_results,
            "cron_expression": cron_expression,
            "hour": hour,
            "minute": minute,
            "day_of_week": day_of_week,
            "created_at": datetime.now(),
            "job": job
        }
        
        logger.info(f"已添加定时任务: {job_id}, cron: {cron_expression or f'{hour}:{minute}'}")
        return True
    
    @staticmethod
    def remove_job(job_id: str) -> bool:
        """移除任务"""
        if job_id not in _jobs:
            return False
        
        scheduler = get_scheduler()
        try:
            scheduler.remove_job(job_id)
            del _jobs[job_id]
            logger.info(f"已移除任务: {job_id}")
            return True
        except Exception as e:
            logger.error(f"移除任务失败: {e}")
            return False
    
    @staticmethod
    def pause_job(job_id: str) -> bool:
        """暂停任务"""
        if job_id not in _jobs:
            return False
        
        scheduler = get_scheduler()
        try:
            scheduler.pause_job(job_id)
            _jobs[job_id]["paused"] = True
            logger.info(f"已暂停任务: {job_id}")
            return True
        except Exception as e:
            logger.error(f"暂停任务失败: {e}")
            return False
    
    @staticmethod
    def resume_job(job_id: str) -> bool:
        """恢复任务"""
        if job_id not in _jobs:
            return False
        
        scheduler = get_scheduler()
        try:
            scheduler.resume_job(job_id)
            _jobs[job_id]["paused"] = False
            logger.info(f"已恢复任务: {job_id}")
            return True
        except Exception as e:
            logger.error(f"恢复任务失败: {e}")
            return False
    
    @staticmethod
    def get_job_info(job_id: str) -> Optional[Dict[str, Any]]:
        """获取任务信息"""
        if job_id not in _jobs:
            return None
        
        job_info = _jobs[job_id].copy()
        job_info.pop("job", None)  # 移除job对象
        
        # 获取下次运行时间
        scheduler = get_scheduler()
        job = scheduler.get_job(job_id)
        if job and job.next_run_time:
            job_info["next_run_time"] = job.next_run_time
        
        return job_info
    
    @staticmethod
    def list_jobs() -> List[Dict[str, Any]]:
        """列出所有任务"""
        result = []
        for job_id in _jobs:
            info = SchedulerService.get_job_info(job_id)
            if info:
                info["job_id"] = job_id
                result.append(info)
        return result
    
    @staticmethod
    def clear_all_jobs():
        """清空所有任务"""
        scheduler = get_scheduler()
        scheduler.remove_all_jobs()
        _jobs.clear()
        logger.info("已清空所有定时任务")
