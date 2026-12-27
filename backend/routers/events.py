from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List
from pydantic import BaseModel
from datetime import datetime
import logging

from database import get_db
from services.event_service import EventService
from services.risk_assessment_service import RiskAssessmentService
from models.event import RiskLevel, EventStatus
from auth import get_current_user, require_admin

router = APIRouter(prefix="/api/events", tags=["events"])
logger = logging.getLogger(__name__)


class EventCreate(BaseModel):
    title: str
    summary: Optional[str] = None
    category: Optional[str] = None
    risk_level: str = "low"


class EventUpdate(BaseModel):
    title: Optional[str] = None
    summary: Optional[str] = None
    category: Optional[str] = None
    status: Optional[str] = None
    risk_level: Optional[str] = None


class EventActionCreate(BaseModel):
    action_type: str
    action_content: str


class EventResponse(BaseModel):
    id: int
    title: str
    summary: Optional[str]
    category: Optional[str]
    status: str
    risk_level: str
    heat_score: float
    sentiment_score: float
    credibility_score: Optional[int] = 0
    source_credibility: Optional[int] = 0
    verification_score: Optional[int] = 0
    spatial_score: Optional[int] = 0
    feature_score: Optional[int] = 0
    credibility_conclusion: Optional[str]
    # Wikimedia Commons 公开类别示意图（非事件现场照片）
    image_url: Optional[str] = None
    article_count: int
    source_count: int
    first_seen_at: Optional[datetime]
    last_seen_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


@router.get("/statistics")
async def get_event_statistics(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取事件统计数据"""
    stats = await EventService.get_event_statistics(db)
    return {"success": True, "data": stats}


@router.get("")
async def list_events(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    risk_level: Optional[str] = None,
    category: Optional[str] = None,
    keyword: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取事件列表"""
    events, total = await EventService.list_events(
        db, skip, limit, status, risk_level, category, keyword
    )
    return {
        "success": True,
        "data": {
            "items": [EventResponse.model_validate(e) for e in events],
            "total": total,
            "skip": skip,
            "limit": limit,
        }
    }


@router.post("")
async def create_event(
    event_data: EventCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    """创建新事件"""
    event = await EventService.create_event(
        db,
        title=event_data.title,
        summary=event_data.summary,
        category=event_data.category,
        risk_level=RiskLevel(event_data.risk_level),
    )
    await db.commit()
    return {"success": True, "data": EventResponse.model_validate(event)}


@router.post("/recategorize")
async def recategorize_events_route(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    """管理员批量执行规则层面事件概括与重分类，并补齐类别示意图"""
    from services.event_summary_service import recategorize_events

    result = await recategorize_events(db)
    return {"success": True, "data": result}


@router.get("/{event_id}")
async def get_event(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取事件详情"""
    event = await EventService.get_event(db, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="事件不存在")
    return {"success": True, "data": EventResponse.model_validate(event)}


@router.put("/{event_id}")
async def update_event(
    event_id: int,
    event_data: EventUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    """更新事件"""
    update_dict = event_data.model_dump(exclude_unset=True)
    
    if "status" in update_dict:
        update_dict["status"] = EventStatus(update_dict["status"])
    if "risk_level" in update_dict:
        update_dict["risk_level"] = RiskLevel(update_dict["risk_level"])
    
    event = await EventService.update_event(db, event_id, **update_dict)
    if not event:
        raise HTTPException(status_code=404, detail="事件不存在")
    
    await db.commit()
    return {"success": True, "data": EventResponse.model_validate(event)}


@router.get("/{event_id}/timeline")
async def get_event_timeline(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取事件时间线"""
    timeline = await EventService.get_event_timeline(db, event_id)
    return {
        "success": True,
        "data": [
            {
                "id": t.id,
                "node_time": t.node_time,
                "node_type": t.node_type,
                "title": t.title,
                "description": t.description,
                "article_id": t.article_id,
            }
            for t in timeline
        ]
    }


@router.get("/{event_id}/articles")
async def get_event_articles(
    event_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取事件关联的文章"""
    articles = await EventService.get_event_articles(db, event_id, skip, limit)
    return {
        "success": True,
        "data": {
            "items": [
                {
                    "id": a.id,
                    "platform": a.platform,
                    "content": a.content,
                    "keyword": a.keyword,
                    "publish_time": a.publish_time,
                    "likes": a.likes,
                    "comments": a.comments,
                    "shares": a.shares,
                    "created_at": a.created_at,
                }
                for a in articles
            ]
        }
    }


@router.post("/{event_id}/actions")
async def add_event_action(
    event_id: int,
    action_data: EventActionCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """添加事件处置动作"""
    action = await EventService.add_event_action(
        db,
        event_id=event_id,
        action_type=action_data.action_type,
        action_content=action_data.action_content,
        operator_id=current_user.id,
    )
    await db.commit()
    return {"success": True, "data": {"id": action.id, "created_at": action.created_at}}


@router.post("/{event_id}/credibility")
async def calculate_event_credibility(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """计算事件可信度（增强版 - 含详细证据）"""
    from services.credibility_service import CredibilityService
    from sqlalchemy import select
    from models.article import Article
    from models.event import EventArticle
    
    event = await EventService.get_event(db, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="事件不存在")
    
    # 获取事件关联的文章
    result = await db.execute(
        select(Article)
        .join(EventArticle, EventArticle.article_id == Article.id)
        .where(EventArticle.event_id == event_id)
        .order_by(Article.created_at.desc())
    )
    articles = result.scalars().all()
    
    if not articles:
        raise HTTPException(status_code=400, detail="该事件无关联文章，无法计算可信度")
    
    # 计算可信度（增强版）
    credibility = await CredibilityService.calculate_credibility(
        articles=list(articles),
        event_description=event.title + (f": {event.summary}" if event.summary else "")
    )
    
    # 更新事件的可信度字段
    event.credibility_score = credibility["overall_score"]
    event.source_credibility = credibility["source_score"]
    event.verification_score = credibility["verification_score"]
    event.spatial_score = credibility["spatial_score"]
    event.feature_score = credibility["feature_score"]
    event.credibility_conclusion = credibility["conclusion"]
    
    await db.commit()
    
    return {"success": True, "data": credibility}


@router.post("/{event_id}/assess")
async def assess_event_risk(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """评估事件风险"""
    event = await EventService.get_event(db, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="事件不存在")
    
    assessment = await RiskAssessmentService.assess_event_risk(
        event_title=event.title,
        event_summary=event.summary or "",
        article_count=event.article_count,
        heat_score=event.heat_score,
        sentiment_score=event.sentiment_score,
    )
    
    return {"success": True, "data": assessment}


@router.post("/{event_id}/response-plan")
async def generate_response_plan(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """生成分级响应建议（L1/L2/L3），并自动触发 I-IV 级应急响应"""
    from services.response_recommendation_service import ResponseRecommendationService

    event = await EventService.get_event(db, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="事件不存在")

    # 生成响应计划（内部按风险/热度/可信度/文章数判定 I-IV 级应急响应）
    response_plan = ResponseRecommendationService.generate_response_plan(
        risk_level=event.risk_level.value,
        credibility_score=event.credibility_score or 50,
        article_count=event.article_count,
        heat_score=event.heat_score,
        sentiment_score=event.sentiment_score,
        event_title=event.title
    )

    # 研判→响应闭环：把自动触发结果写入事件动作记录，operator 取当前用户
    try:
        await EventService.add_event_action(
            db,
            event_id=event_id,
            action_type="response_plan",
            action_content=(
                f"{current_user.username} 生成 {response_plan['response_level']} 分级响应方案，"
                f"自动触发 {response_plan['emergency_level']} 级应急响应"
                f"（{response_plan['emergency_level_name']}，{response_plan['emergency_time_limit']}，"
                f"牵头单位：{response_plan['emergency_lead_unit']}）；"
                f"建议报告章节：{'/'.join(response_plan['emergency_report_sections'])}；"
                f"综合判定分 {response_plan['emergency_score']}；需人工确认后执行"
            ),
            operator_id=current_user.id,
        )
        await db.commit()
    except Exception as e:
        # 动作记录失败不影响响应方案返回，避免接口 500
        logger.warning(f"记录响应联动动作失败: {e}")
        await db.rollback()

    return {"success": True, "data": response_plan}


@router.post("/{event_id}/assign")
async def assign_event(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """指派事件处理"""
    event = await EventService.update_event(
        db, event_id, status=EventStatus.handling
    )
    if not event:
        raise HTTPException(status_code=404, detail="事件不存在")
    
    await EventService.add_event_action(
        db,
        event_id=event_id,
        action_type="assign",
        action_content=f"事件已被 {current_user.username} 指派处理",
        operator_id=current_user.id,
    )
    
    await db.commit()
    return {"success": True, "message": "事件已指派"}


@router.post("/{event_id}/resolve")
async def resolve_event(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """标记事件为已解决"""
    event = await EventService.update_event(
        db, event_id, status=EventStatus.resolved
    )
    if not event:
        raise HTTPException(status_code=404, detail="事件不存在")
    
    await EventService.add_event_action(
        db,
        event_id=event_id,
        action_type="resolve",
        action_content=f"事件已被 {current_user.username} 标记为已解决",
        operator_id=current_user.id,
    )
    
    await db.commit()
    return {"success": True, "message": "事件已解决"}
