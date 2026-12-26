"""热点流量阈值监控接口：查看状态、手工检查、启停与运行时调参。"""
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from auth.dependencies import get_current_user, require_admin
from models.user import User
from services import hotspot_monitor_service as monitor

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
