from fastapi import APIRouter, Depends, HTTPException
from models.user import User
from auth.dependencies import require_admin
from services.scheduler_service import SchedulerService
from schemas import (
    SchedulerOnceJobRequest,
    SchedulerIntervalJobRequest,
    SchedulerCronJobRequest,
    SchedulerJobInfo
)
from typing import List

router = APIRouter(prefix="/api/scheduler", tags=["scheduler"])


@router.post("/jobs/once", response_model=dict)
async def add_once_job(
    body: SchedulerOnceJobRequest,
    _: User = Depends(require_admin),
):
    """添加单次任务"""
    success = SchedulerService.add_once_job(
        job_id=body.job_id,
        keyword=body.keyword,
        platform=body.platform,
        max_results=body.max_results,
        run_date=body.run_date,
        interactive_mode=body.interactive_mode
    )
    if not success:
        raise HTTPException(status_code=409, detail="任务ID已存在")
    return {"success": True, "job_id": body.job_id}


@router.post("/jobs/interval", response_model=dict)
async def add_interval_job(
    body: SchedulerIntervalJobRequest,
    _: User = Depends(require_admin),
):
    """添加循环任务"""
    success = SchedulerService.add_interval_job(
        job_id=body.job_id,
        keyword=body.keyword,
        platform=body.platform,
        max_results=body.max_results,
        interval_minutes=body.interval_minutes,
        start_date=body.start_date,
        end_date=body.end_date,
        interactive_mode=body.interactive_mode
    )
    if not success:
        raise HTTPException(status_code=409, detail="任务ID已存在")
    return {"success": True, "job_id": body.job_id}


@router.post("/jobs/cron", response_model=dict)
async def add_cron_job(
    body: SchedulerCronJobRequest,
    _: User = Depends(require_admin),
):
    """添加定时任务（Cron）"""
    success = SchedulerService.add_cron_job(
        job_id=body.job_id,
        keyword=body.keyword,
        platform=body.platform,
        max_results=body.max_results,
        cron_expression=body.cron_expression,
        hour=body.hour,
        minute=body.minute,
        day_of_week=body.day_of_week,
        interactive_mode=body.interactive_mode
    )
    if not success:
        raise HTTPException(status_code=409, detail="任务ID已存在")
    return {"success": True, "job_id": body.job_id}


@router.delete("/jobs/{job_id}")
async def remove_job(
    job_id: str,
    _: User = Depends(require_admin),
):
    """删除任务"""
    success = SchedulerService.remove_job(job_id)
    if not success:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"success": True}


@router.post("/jobs/{job_id}/pause")
async def pause_job(
    job_id: str,
    _: User = Depends(require_admin),
):
    """暂停任务"""
    success = SchedulerService.pause_job(job_id)
    if not success:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"success": True}


@router.post("/jobs/{job_id}/resume")
async def resume_job(
    job_id: str,
    _: User = Depends(require_admin),
):
    """恢复任务"""
    success = SchedulerService.resume_job(job_id)
    if not success:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"success": True}


@router.get("/jobs/{job_id}", response_model=SchedulerJobInfo)
async def get_job(
    job_id: str,
    _: User = Depends(require_admin),
):
    """获取任务信息"""
    job_info = SchedulerService.get_job_info(job_id)
    if not job_info:
        raise HTTPException(status_code=404, detail="任务不存在")
    job_info["job_id"] = job_id
    return SchedulerJobInfo(**job_info)


@router.get("/jobs", response_model=List[SchedulerJobInfo])
async def list_jobs(_: User = Depends(require_admin)):
    """列出所有任务"""
    jobs = SchedulerService.list_jobs()
    return [SchedulerJobInfo(**job) for job in jobs]


@router.delete("/jobs")
async def clear_all_jobs(_: User = Depends(require_admin)):
    """清空所有任务"""
    SchedulerService.clear_all_jobs()
    return {"success": True}
