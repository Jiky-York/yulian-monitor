from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from urllib.parse import quote
from datetime import timedelta
from pydantic import BaseModel
from database import get_db
from services.report_service import ReportService
from auth import get_current_user
from utils.datetime_utils import parse_date_in_bjt

router = APIRouter(prefix="/api/reports", tags=["reports"])


class ReportGenerateRequest(BaseModel):
    report_type: str
    event_id: Optional[int] = None
    date: Optional[str] = None
    # 专题报告与自定义统计区间使用的可选字段，旧请求不受影响
    keyword: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


@router.get("")
async def list_reports(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    report_type: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取报告列表"""
    reports, total = await ReportService.list_reports(db, skip, limit, report_type)
    return {
        "success": True,
        "data": {
            "items": [
                {
                    "id": r.id,
                    "report_type": r.report_type,
                    "title": r.title,
                    "summary": r.summary,
                    "event_id": r.event_id,
                    "topic_id": r.topic_id,
                    "start_date": r.start_date,
                    "end_date": r.end_date,
                    "created_at": r.created_at,
                }
                for r in reports
            ],
            "total": total,
        }
    }


@router.get("/{report_id}")
async def get_report(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取报告详情"""
    report = await ReportService.get_report(db, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在")
    
    return {
        "success": True,
            "data": {
                "id": report.id,
                "report_type": report.report_type,
                "title": report.title,
                "summary": report.summary,
                "content": report.content,
                "format": report.format,
                "metadata": report.meta_data,
                "event_id": report.event_id,
                "topic_id": report.topic_id,
                "start_date": report.start_date,
            "end_date": report.end_date,
            "created_at": report.created_at,
        }
    }


@router.post("/generate")
async def generate_report(
    request: ReportGenerateRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """生成报告：日报/周报/月报/事件快报/专题报告"""
    try:
        if request.report_type == "daily":
            if not request.date:
                raise HTTPException(status_code=400, detail="日报需要提供日期")
            date = parse_date_in_bjt(request.date)
            report = await ReportService.generate_daily_report(
                db, date, generated_by=current_user.id
            )
        elif request.report_type == "event":
            if not request.event_id:
                raise HTTPException(status_code=400, detail="事件快报需要提供事件ID")
            report = await ReportService.generate_event_report(
                db, request.event_id, generated_by=current_user.id
            )
        elif request.report_type == "weekly":
            date = parse_date_in_bjt(request.date) if request.date else None
            report = await ReportService.generate_weekly_report(
                db, date, generated_by=current_user.id
            )
        elif request.report_type == "monthly":
            date = parse_date_in_bjt(request.date) if request.date else None
            report = await ReportService.generate_monthly_report(
                db, date, generated_by=current_user.id
            )
        elif request.report_type == "topic":
            keyword = (request.keyword or "").strip()[:64] or None
            if not keyword and not request.event_id:
                raise HTTPException(
                    status_code=400, detail="专题报告需要提供关键词或事件ID"
                )
            report = await ReportService.generate_topic_report(
                db,
                keyword=keyword,
                event_id=request.event_id,
                start_date=parse_date_in_bjt(request.start_date) if request.start_date else None,
                # 结束日期按北京时间取当日末（次日 00:00 为开区间上界）
                end_date=parse_date_in_bjt(request.end_date) + timedelta(days=1) if request.end_date else None,
                generated_by=current_user.id,
            )
        else:
            raise HTTPException(status_code=400, detail="不支持的报告类型")
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    await db.commit()
    return {
        "success": True,
        "data": {
            "id": report.id,
            "title": report.title,
        }
    }


@router.delete("/{report_id}")
async def delete_report(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """删除报告"""
    deleted = await ReportService.delete_report(db, report_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="报告不存在")

    await db.commit()
    return {
        "success": True,
        "message": "报告已删除",
    }


@router.get("/{report_id}/export")
async def export_report(
    report_id: int,
    format: str = Query("markdown", pattern="^(markdown|pdf|word)$"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """导出报告"""
    report = await ReportService.get_report(db, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在")
    
    if format == "markdown":
        return {
            "success": True,
            "data": {
                "format": "markdown",
                "content": report.content,
                "filename": f"{report.title}.md",
            }
        }

    # pdf / word 返回真实文件流，不再返回「暂不支持」的假成功
    if format == "pdf":
        media_type = "application/pdf"
        suffix = ".pdf"
    else:
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        suffix = ".docx"

    title = report.title or "舆情报告"
    filename = f"{title}{suffix}"
    try:
        if format == "pdf":
            file_bytes = ReportService.build_pdf(title, report.content or "")
        else:
            file_bytes = ReportService.build_docx(title, report.content or "")
    except ImportError as e:
        raise HTTPException(status_code=503, detail=f"导出依赖未安装: {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"导出 {format} 失败: {e}")

    return Response(
        content=file_bytes,
        media_type=media_type,
        headers={
            # 中文文件名用 RFC 5987 编码，避免下载时乱码
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Content-Length": str(len(file_bytes)),
        },
    )
