import json
import time
import logging
import threading
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import log_config
log_config.setup_logging()

from database import init_db
from config import get_settings
from routers.auth import router as auth_router
from routers.articles import router as articles_router
from routers.admin import router as admin_router
from routers.crawler import router as crawler_router
from routers.alerts import router as alerts_router
from routers.analysis import router as analysis_router
from routers.events import router as events_router
from routers.warnings import router as warnings_router
from routers.reports import router as reports_router
from routers.scheduler import router as scheduler_router
from routers.monitor import router as monitor_router

settings = get_settings()
logger = logging.getLogger("access")
error_logger = logging.getLogger("error")


def _public_sync_enabled() -> bool:
    """官方 bulk 源开启，或舆情源未被显式关闭时，才在启动时同步真实公开数据。"""
    if any(s.get("enabled") and s.get("bulk") for s in settings.official_sources_list):
        return True
    raw = (settings.public_opinion_sources or "").strip()
    if raw.lower() in ("false", "off", "disabled", "null", "none"):
        return False
    try:
        parsed = json.loads(raw or "[]")
    except (ValueError, TypeError):
        return True  # 配置无法解析时按未显式关闭处理，使用默认源
    if isinstance(parsed, list) and parsed:
        # 显式给出源列表且全部 enabled=False 才算关闭
        return any(not isinstance(s, dict) or s.get("enabled", True) for s in parsed)
    return True  # 空数组 = 使用内置默认三源


def _run_startup_public_sync():
    try:
        from services.public_sync_service import sync_public_sources
        result = sync_public_sources()
        logging.getLogger(__name__).info("公开数据源启动同步完成: %s", result)
    except Exception as exc:
        logging.getLogger(__name__).warning("公开数据源启动同步失败（不影响 API 服务）: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    logging.getLogger(__name__).info("Database initialised — tables created/verified")
    # 热点流量阈值监控：仅做轻量级 HTTP 探测，超阈值才触发实际采集
    try:
        from services.hotspot_monitor_service import start_monitor
        start_monitor()
    except Exception as exc:
        logging.getLogger(__name__).warning("热点监控启动失败（不影响 API 服务）: %s", exc)
    # 常规巡检关键词：服务启动时按配置发起一轮并发批量采集，留空则只按热榜阈值触发
    try:
        from services.crawler_service import trigger_batch
        keywords = settings.crawler_batch_keywords_list[:8]
        if keywords:
            submitted = trigger_batch(keywords, "all", 20, settings)
            logging.getLogger(__name__).info(
                "常规巡检关键词已投递 %d 个并发采集任务（%d 个关键词 × 平台展开）",
                len(submitted), len(keywords))
    except Exception as exc:
        logging.getLogger(__name__).warning("常规巡检关键词投递失败（不影响 API 服务）: %s", exc)
    # 真实公开数据源批量同步：仅在 lifespan 内启动一次 daemon 线程，import 不触发
    try:
        if _public_sync_enabled():
            threading.Thread(target=_run_startup_public_sync, daemon=True,
                             name="public-sync-startup").start()
        else:
            logging.getLogger(__name__).info("公开数据源同步未启用，跳过启动同步")
    except Exception as exc:
        logging.getLogger(__name__).warning("公开数据源启动同步投递失败（不影响 API 服务）: %s", exc)
    yield
    try:
        from services.scheduler_service import stop_scheduler
        stop_scheduler()
    except Exception:
        pass


app = FastAPI(
    title="慧眼舆情监测系统 API",
    description="事件级舆情智能研判与预警平台 - AI驱动的多源舆情事件发现、风险评估与处置平台",
    version="3.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # 让前端跨域下载 PDF/Word 时能读到中文文件名
    expose_headers=["Content-Disposition"],
)


# ── Access logger middleware ──────────────────────────────────────────────────
@app.middleware("http")
async def access_log_middleware(request: Request, call_next):
    start = time.time()
    try:
        response = await call_next(request)
        elapsed = round((time.time() - start) * 1000, 1)
        logger.info(
            f"{request.client.host} {request.method} {request.url.path} "
            f"-> {response.status_code} ({elapsed}ms)"
        )
        return response
    except Exception as exc:
        elapsed = round((time.time() - start) * 1000, 1)
        error_logger.error(f"Unhandled exception on {request.method} {request.url.path}: {exc}", exc_info=True)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(articles_router)
app.include_router(admin_router)
app.include_router(crawler_router)
app.include_router(alerts_router)
app.include_router(analysis_router)

# ── V3.0 新路由 ──────────────────────────────────────────────────────────────
app.include_router(events_router)
app.include_router(warnings_router)
app.include_router(reports_router)
app.include_router(scheduler_router)
app.include_router(monitor_router)


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "3.0.0"}
