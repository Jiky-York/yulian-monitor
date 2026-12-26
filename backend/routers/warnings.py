from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Any, Optional, List
from pydantic import BaseModel
from datetime import datetime
from starlette.concurrency import run_in_threadpool

from database import get_db
from services.warning_service import WarningService
from models.warning import WarningStatus
from auth import get_current_user, require_admin

router = APIRouter(prefix="/api/warnings", tags=["warnings"])


def _enum_value(value: Any, default: str = "new") -> str:
    """枚举字段可能为 NULL（历史数据），避免直接取 .value 崩溃"""
    return str(getattr(value, "value", value) or default)


class WarningRuleCreate(BaseModel):
    name: str
    keywords: List[str]
    platforms: List[str]
    threshold: int = 1
    risk_threshold: float = 0.0
    sentiment_threshold: float = 0.0
    enabled: bool = True


class WarningRuleUpdate(BaseModel):
    name: Optional[str] = None
    keywords: Optional[List[str]] = None
    platforms: Optional[List[str]] = None
    threshold: Optional[int] = None
    risk_threshold: Optional[float] = None
    sentiment_threshold: Optional[float] = None
    enabled: Optional[bool] = None


class WarningRecordCreate(BaseModel):
    rule_id: Optional[int] = None
    event_id: Optional[int] = None
    title: str
    description: Optional[str] = None
    risk_level: str


class WarningActionCreate(BaseModel):
    action_type: str
    action_content: str


@router.get("/statistics")
async def get_warning_statistics(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取预警统计数据"""
    stats = await WarningService.get_warning_statistics(db)
    return {"success": True, "data": stats}


@router.get("/rules")
async def list_warning_rules(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    enabled: Optional[bool] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取预警规则列表"""
    rules, total = await WarningService.list_warning_rules(db, skip, limit, enabled)
    return {
        "success": True,
        "data": {
            "items": [
                {
                    "id": r.id,
                    "name": r.name,
                    "keywords": r.keywords,
                    "platforms": r.platforms,
                    "threshold": r.threshold,
                    "risk_threshold": r.risk_threshold,
                    "sentiment_threshold": r.sentiment_threshold,
                    "enabled": r.enabled,
                    "created_at": r.created_at,
                }
                for r in rules
            ],
            "total": total,
        }
    }


@router.post("/rules")
async def create_warning_rule(
    rule_data: WarningRuleCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    """创建预警规则"""
    rule = await WarningService.create_warning_rule(
        db,
        name=rule_data.name,
        keywords=rule_data.keywords,
        platforms=rule_data.platforms,
        threshold=rule_data.threshold,
        risk_threshold=rule_data.risk_threshold,
        sentiment_threshold=rule_data.sentiment_threshold,
        enabled=rule_data.enabled,
        created_by=current_user.id,
    )
    await db.commit()
    return {"success": True, "data": {"id": rule.id}}


@router.post("/rules/evaluate")
async def evaluate_warning_rules(
    current_user=Depends(require_admin),
):
    """手工触发预警规则求值（admin），复用采集流程的求值引擎"""
    from config import get_settings
    from services import warning_engine_service

    # 求值引擎是同步入口（内部 asyncio.run + 自建引擎），放到线程池避免阻塞事件循环
    created = await run_in_threadpool(
        warning_engine_service.evaluate_rules, get_settings().database_url
    )
    return {"success": True, "data": {"created": created}}


@router.put("/rules/{rule_id}")
async def update_warning_rule(
    rule_id: int,
    rule_data: WarningRuleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    """更新预警规则"""
    update_dict = rule_data.model_dump(exclude_unset=True)
    rule = await WarningService.update_warning_rule(db, rule_id, **update_dict)
    if not rule:
        raise HTTPException(status_code=404, detail="预警规则不存在")

    await db.commit()
    return {"success": True, "data": {"id": rule.id}}


@router.delete("/rules/{rule_id}")
async def delete_warning_rule(
    rule_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    """删除预警规则"""
    deleted = await WarningService.delete_warning_rule(db, rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="预警规则不存在")

    await db.commit()
    return {"success": True}


@router.get("/records")
async def list_warning_records(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    risk_level: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取预警记录列表"""
    records, total = await WarningService.list_warning_records(
        db, skip, limit, status, risk_level
    )
    return {
        "success": True,
        "data": {
            "items": [
                {
                    "id": r.id,
                    "rule_id": r.rule_id,
                    "event_id": r.event_id,
                    "title": r.title,
                    "description": r.description,
                    "risk_level": r.risk_level,
                    "status": _enum_value(r.status),
                    "trigger_count": r.trigger_count,
                    "assigned_to": r.assigned_to,
                    "created_at": r.created_at,
                    "updated_at": r.updated_at,
                }
                for r in records
            ],
            "total": total,
        }
    }


@router.post("/records")
async def create_warning_record(
    record_data: WarningRecordCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """创建预警记录"""
    record = await WarningService.create_warning_record(
        db,
        rule_id=record_data.rule_id,
        event_id=record_data.event_id,
        title=record_data.title,
        description=record_data.description,
        risk_level=record_data.risk_level,
    )
    await db.commit()
    return {"success": True, "data": {"id": record.id}}


@router.get("/records/{record_id}")
async def get_warning_record(
    record_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取预警记录详情"""
    record = await WarningService.get_warning_record(db, record_id)
    if not record:
        raise HTTPException(status_code=404, detail="预警记录不存在")
    
    return {
        "success": True,
        "data": {
            "id": record.id,
            "rule_id": record.rule_id,
            "event_id": record.event_id,
            "title": record.title,
            "description": record.description,
            "risk_level": record.risk_level,
            "status": _enum_value(record.status),
            "trigger_count": record.trigger_count,
            "assigned_to": record.assigned_to,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }
    }


@router.post("/records/{record_id}/ack")
async def acknowledge_warning(
    record_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """确认预警"""
    record = await WarningService.update_warning_record(
        db, record_id, status=WarningStatus.acknowledged
    )
    if not record:
        raise HTTPException(status_code=404, detail="预警记录不存在")
    
    await WarningService.add_warning_action(
        db,
        warning_id=record_id,
        action_type="acknowledge",
        action_content=f"预警已被 {current_user.username} 确认",
        operator_id=current_user.id,
    )
    
    await db.commit()
    return {"success": True, "message": "预警已确认"}


@router.post("/records/{record_id}/assign")
async def assign_warning(
    record_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """指派预警"""
    record = await WarningService.update_warning_record(
        db, record_id, status=WarningStatus.handling, assigned_to=current_user.id
    )
    if not record:
        raise HTTPException(status_code=404, detail="预警记录不存在")
    
    await WarningService.add_warning_action(
        db,
        warning_id=record_id,
        action_type="assign",
        action_content=f"预警已被指派给 {current_user.username}",
        operator_id=current_user.id,
    )
    
    await db.commit()
    return {"success": True, "message": "预警已指派"}


@router.post("/records/{record_id}/resolve")
async def resolve_warning(
    record_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """解决预警"""
    record = await WarningService.update_warning_record(
        db, record_id, status=WarningStatus.resolved
    )
    if not record:
        raise HTTPException(status_code=404, detail="预警记录不存在")
    
    await WarningService.add_warning_action(
        db,
        warning_id=record_id,
        action_type="resolve",
        action_content=f"预警已被 {current_user.username} 标记为已解决",
        operator_id=current_user.id,
    )
    
    await db.commit()
    return {"success": True, "message": "预警已解决"}
