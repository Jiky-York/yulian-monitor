import logging
import sys
import os
import threading
from typing import Optional

from utils.datetime_utils import now_bjt

logger = logging.getLogger("MonitoringCrawler")

_state: dict = {
    "running": False,
    "last_run": None,
    "last_keyword": None,
    "last_count": 0,
    "last_error": None,
    "thread": None,
}


def get_status() -> dict:
    return {
        "running": _state["running"],
        "last_run": _state["last_run"],
        "last_keyword": _state["last_keyword"],
        "last_count": _state["last_count"],
        "last_error": _state["last_error"],
    }


def _save_results_sync(results: list, db_url: str):
    """Save list of dicts to PostgreSQL synchronously (called from thread)."""
    import asyncio
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy import select

    def _clean_str(value, max_len: Optional[int] = None) -> str:
        if value is None:
            text = ""
        else:
            text = str(value).strip()
        if max_len is not None and len(text) > max_len:
            return text[:max_len]
        return text

    def _clean_int(value) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    def _normalize_item(item: dict) -> dict:
        normalized = {
            "platform": _clean_str(item.get("platform", ""), 32),
            "content": _clean_str(item.get("content", "")),
            "keyword": _clean_str(item.get("keyword", ""), 64),
            "publish_time": _clean_str(item.get("publish_time", ""), 64),
            "ip_address": _clean_str(item.get("ip_address", ""), 64),
            "likes": _clean_int(item.get("likes", 0)),
            "comments": _clean_int(item.get("comments", 0)),
            "shares": _clean_int(item.get("shares", 0)),
            "user_id_social": _clean_str(item.get("user_id", ""), 128),
            "source_url": _clean_str(item.get("source_url", "")),
            "crawl_time": _clean_str(item.get("crawl_time", ""), 32),
            "ai_passed": bool(item.get("ai_passed", True)),
            "ai_filter_reason": item.get("ai_filter_reason"),
        }

        if len(str(item.get("publish_time", ""))) > 64:
            logger.warning(
                "[CrawlerService] publish_time 字段超长，已截断。keyword=%s, raw_publish_time=%s",
                normalized["keyword"],
                str(item.get("publish_time", ""))[:120],
            )

        return normalized

    async def _async_save():
        engine = create_async_engine(db_url, echo=False)
        Session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with Session() as session:
            from models.article import Article
            for item in results:
                normalized = _normalize_item(item)
                exists_stmt = select(Article.id).where(
                    Article.platform == normalized["platform"],
                    Article.content == normalized["content"],
                    Article.keyword == normalized["keyword"],
                    Article.publish_time == normalized["publish_time"],
                ).limit(1)
                with session.no_autoflush:
                    existing = await session.execute(exists_stmt)
                if existing.scalar_one_or_none() is not None:
                    continue

                article = Article(
                    platform=normalized["platform"],
                    content=normalized["content"],
                    keyword=normalized["keyword"],
                    publish_time=normalized["publish_time"],
                    ip_address=normalized["ip_address"],
                    likes=normalized["likes"],
                    comments=normalized["comments"],
                    shares=normalized["shares"],
                    user_id_social=normalized["user_id_social"],
                    source_url=normalized["source_url"],
                    crawl_time=normalized["crawl_time"],
                    ai_passed=normalized["ai_passed"],
                    ai_filter_reason=normalized["ai_filter_reason"],
                )
                session.add(article)
            await session.commit()
        await engine.dispose()

    asyncio.run(_async_save())


def _trigger_auto_event_generation(db_url: str):
    import asyncio
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy.orm import sessionmaker
    
    async def _async_generate():
        engine = create_async_engine(db_url, echo=False)
        Session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with Session() as session:
            from services.auto_event_service import AutoEventService
            events = await AutoEventService.auto_create_events_from_recent_articles(
                session, hours=24, auto_approve=True
            )
            logger.info(f"[AutoEvent] 自动生成了 {len(events)} 个事件")
        await engine.dispose()
    
    asyncio.run(_async_generate())


def _trigger_auto_event_generation_in_background(db_url: str):
    def _worker():
        try:
            _trigger_auto_event_generation(db_url)
        except Exception as e:
            logger.warning(f"[CrawlerService] 自动事件生成失败: {e}")
        # 事件更新后立刻求值预警规则，让「采集→事件→预警」闭环自动跑通
        try:
            from services.warning_engine_service import evaluate_rules
            count = evaluate_rules(db_url)
            if count:
                logger.info(f"[CrawlerService] 自动预警新增 {count} 条")
        except Exception as e:
            logger.warning(f"[CrawlerService] 自动预警求值跳过: {e}")

    threading.Thread(target=_worker, daemon=True).start()


# 本地灾害主题词典：AI 接口不可用时的可解释降级规则
DISASTER_WORDS = (
    "地震", "暴雨", "洪水", "台风", "滑坡", "泥石流", "火灾", "内涝", "暴雪", "干旱",
    "塌方", "海啸", "高温", "寒潮", "山火", "灾情", "受灾", "救援", "应急", "预警",
    "震级", "余震", "积水", "溃堤", "避险", "转移", "伤亡", "失联", "灾后", "速报",
)


def _local_relevance_filter(results: list, keyword: str) -> list:
    """不用大模型的规则过滤：命中灾害主题词才入库，理由可追溯。"""
    annotated = []
    for item in results:
        row = dict(item)
        content = str(row.get("content") or "")
        # 只用正文判定相关性：搜索关键词本身往往就含「地震」等词，
        # 若把关键词拼进待判定文本，任何噪声都会被误判为相关。
        passed = any(word in content for word in DISASTER_WORDS)
        row["ai_passed"] = passed
        row["ai_filter_reason"] = (
            f"本地规则：正文命中灾害主题词，关键词「{keyword}」（AI 接口不可用时的降级过滤）" if passed
            else "本地规则：正文未命中灾害主题词，判为噪声"
        )
        annotated.append(row)
    return annotated


def _annotate_results(raw_results: list, ai_api_key: str, ai_base_url: str, ai_model: str):
    """AI 优先、规则兜底；任何 AI 故障都不再导致「0 条入库」。"""
    key = (ai_api_key or "").strip()
    placeholder = not key or "replace-with" in key or key == "<empty>"
    if placeholder:
        logger.info("[CrawlerService] 未配置有效 AI 密钥，使用本地灾害主题规则过滤")
        return _local_relevance_filter(raw_results, _state["last_keyword"] or ""), "local"
    try:
        from services.ai_filter_service import AIFilter
        ai = AIFilter(base_url=ai_base_url, api_key=ai_api_key, model=ai_model)
        _, annotated = ai.filter_with_all(raw_results)
        return annotated, "ai"
    except Exception as exc:
        logger.warning("[CrawlerService] AI 过滤失败，降级为本地规则: %s", exc)
        return _local_relevance_filter(raw_results, _state["last_keyword"] or ""), "local"


def _browser_crawl(keyword: str, platform: str, max_results: int,
                   interactive_mode: bool) -> list:
    """可选回退：仅在显式开启 CRAWLER_BROWSER_FALLBACK 或指定 browser 引擎时使用。"""
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    for path in (backend_root, project_root):
        if path not in sys.path:
            sys.path.insert(0, path)
    from crawler.real_data_crawler import RealDataCrawler

    user_data_dir = os.path.join(project_root, "crawler_user_data")
    os.makedirs(user_data_dir, exist_ok=True)
    logger.info(f"[CrawlerService] 使用用户数据目录: {user_data_dir}")
    crawler = RealDataCrawler(user_data_path=user_data_dir, enable_sqlite_storage=False)
    if not interactive_mode:
        def _non_interactive_wait(platform_name: str, reason: str) -> bool:
            logger.warning(f"[CrawlerService] {platform_name} 检测到{reason}，当前为非交互模式，继续尝试抓取")
            return False

        if hasattr(crawler, "_wait_for_login"):
            crawler._wait_for_login = lambda p, kws: _non_interactive_wait(p, "登录页")  # type: ignore[attr-defined]
        if hasattr(crawler, "_wait_for_captcha"):
            crawler._wait_for_captcha = lambda p, kws: _non_interactive_wait(p, "验证码")  # type: ignore[attr-defined]
    try:
        return crawler.direct_search(keyword, platform, max_results)
    finally:
        crawler.close()


def _record_job(db_url: str, keyword: str, platform: str, status: str,
                collected: int, passed: int, filtered: int,
                duration: float, quality: float, error: str):
    """任务历史落库；该模块失败不影响采集主链路。"""
    try:
        from services.crawler_job_service import record_job
        return record_job(
            db_url, keyword=keyword, platform=platform, status=status,
            articles_collected=collected, articles_passed=passed,
            articles_filtered=filtered, duration_seconds=duration,
            quality_score=quality, error_message=error or None,
        )
    except Exception as exc:
        logger.warning("[CrawlerService] 任务历史写入跳过: %s", exc)
        return -1


def _crawler_thread(keyword: str, platform: str, max_results: int, db_url: str,
                    ai_api_key: str, ai_base_url: str, ai_model: str,
                    interactive_mode: bool = False, engine: str = "http",
                    http_timeout: float = 12.0, browser_fallback: bool = False,
                    custom_sources: Optional[dict] = None, fixture_path: str = "",
                    official_sources: Optional[list] = None, sleep_scale: float = 0.45):
    import time as _time
    started = _time.time()
    _state["running"] = True
    _state["last_error"] = None
    _state["last_keyword"] = keyword
    _state["last_run"] = now_bjt().strftime("%Y-%m-%d %H:%M:%S")
    _state["last_engine"] = engine
    raw_results: list = []
    source_errors: list = []
    engine_used = engine

    try:
        logger.info("[CrawlerService] 开始采集: keyword=%s, platform=%s, engine=%s, interactive=%s",
                    keyword, platform, engine, interactive_mode)
        if engine == "http":
            from crawler.http_crawler import HttpCrawler
            crawler = HttpCrawler(
                timeout=http_timeout, sleep_scale=sleep_scale,
                custom_sources=custom_sources, fixture_path=fixture_path,
                official_sources=official_sources,
            )
            try:
                raw_results = crawler.direct_search(keyword, platform, max_results)
                source_errors = list(crawler.last_errors)
            finally:
                crawler.close()
            if not raw_results and browser_fallback:
                logger.info("[CrawlerService] HTTP 无结果，尝试可选浏览器回退")
                try:
                    raw_results = _browser_crawl(keyword, platform, max_results, interactive_mode)
                    engine_used = "browser"
                except Exception as exc:
                    source_errors.append(f"浏览器回退失败: {exc}")
        else:
            raw_results = _browser_crawl(keyword, platform, max_results, interactive_mode)
            engine_used = "browser"

        logger.info("[CrawlerService] 采集完成，原始数据 %d 条 (engine=%s)", len(raw_results), engine_used)
        if source_errors:
            logger.warning("[CrawlerService] 部分数据源不可用: %s", "; ".join(source_errors[:5]))

        annotated, filter_mode = _annotate_results(raw_results, ai_api_key, ai_base_url, ai_model)
        _state["last_engine"] = engine_used
        _state["last_filter"] = filter_mode

        _save_results_sync(annotated, db_url)
        _state["last_count"] = len(annotated)
        _state["last_error"] = "; ".join(source_errors[:2]) if source_errors else None
        passed_count = sum(1 for row in annotated if row.get("ai_passed"))
        logger.info("[CrawlerService] 数据保存完成，共 %d 条（通过 %d，过滤 %d，过滤方式 %s）",
                    len(annotated), passed_count, len(annotated) - passed_count, filter_mode)

        quality = round(passed_count / len(annotated) * 100, 1) if annotated else 0.0
        _record_job(db_url, keyword, platform, "completed", len(annotated),
                    passed_count, len(annotated) - passed_count,
                    _time.time() - started, quality, _state["last_error"] or "")

        logger.info("[CrawlerService] 触发自动事件生成与预警求值...")
        _trigger_auto_event_generation_in_background(db_url)

    except Exception as e:
        _state["last_error"] = str(e)
        logger.error(f"[CrawlerService] 爬虫线程异常: {e}", exc_info=True)
        _record_job(db_url, keyword, platform, "failed", 0, 0, 0,
                    _time.time() - started, 0.0, str(e))
    finally:
        _state["running"] = False


def trigger_crawl(keyword: str, platform: str, max_results: int, settings, interactive_mode: bool = False) -> bool:
    if _state["running"]:
        return False

    t = threading.Thread(
        target=_crawler_thread,
        kwargs={
            "keyword": keyword, "platform": platform, "max_results": max_results,
            "db_url": settings.database_url, "ai_api_key": settings.ai_api_key,
            "ai_base_url": settings.ai_base_url, "ai_model": settings.ai_model,
            "interactive_mode": interactive_mode,
            "engine": getattr(settings, "crawler_engine", "http"),
            "http_timeout": getattr(settings, "crawler_http_timeout", 12.0),
            "browser_fallback": getattr(settings, "crawler_browser_fallback", False),
            "custom_sources": getattr(settings, "http_sources_map", {}),
            "fixture_path": getattr(settings, "crawler_fixture_path", ""),
            "official_sources": getattr(settings, "official_sources_list", []),
            "sleep_scale": getattr(settings, "crawler_sleep_scale", 0.45),
        },
        daemon=True,
    )
    _state["thread"] = t
    t.start()
    return True
