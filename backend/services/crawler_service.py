import logging
import sys
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from utils.datetime_utils import now_bjt

logger = logging.getLogger("MonitoringCrawler")

# 平台为 all 时批量任务展开到的平台列表
BATCH_PLATFORMS = ("微博", "抖音", "小红书")
_DEFAULT_MAX_WORKERS = 4
_MAX_WORKERS_LIMIT = 32

_state: dict = {
    "running": False,       # 是否有活跃采集任务（取代原来的单任务互斥）
    "last_run": None,
    "last_keyword": None,
    "last_count": 0,
    "last_error": None,
    "thread": None,
}

# 并发任务池：线程安全字典 + 有界线程池；提交数量不超过 max_workers，池满直接拒绝
_pool_lock = threading.Lock()
_executor: Optional[ThreadPoolExecutor] = None
_pool: dict = {"max_workers": _DEFAULT_MAX_WORKERS, "tasks": {}}


def _set_state(**kwargs) -> None:
    """多个线程同时写状态时统一加锁，get_status() 返回结构保持旧键不变。"""
    with _pool_lock:
        _state.update(kwargs)


def get_status() -> dict:
    with _pool_lock:
        return {
            "running": _state["running"],
            "last_run": _state["last_run"],
            "last_keyword": _state["last_keyword"],
            "last_count": _state["last_count"],
            "last_error": _state["last_error"],
        }


def get_pool_status() -> dict:
    """任务池快照：active=已占用槽位（含排队中），queued=尚未开始执行的任务。"""
    with _pool_lock:
        tasks = [
            {
                "id": task_id,
                "keyword": info["keyword"],
                "platform": info["platform"],
                "started_at": info["started_at"],
                "state": info["state"],
            }
            for task_id, info in _pool["tasks"].items()
        ]
        return {
            "active": len(tasks),
            "max_workers": _pool["max_workers"],
            "queued": sum(1 for t in tasks if t["state"] == "queued"),
            "tasks": tasks,
        }


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _max_workers(settings=None) -> int:
    """优先用 Settings 的配置，缺省时回落到环境变量（config.py 已加载 .env）。"""
    value = getattr(settings, "crawler_max_workers", None)
    if value is None:
        value = os.getenv("CRAWLER_MAX_WORKERS", _DEFAULT_MAX_WORKERS)
    return max(1, min(_MAX_WORKERS_LIMIT, _as_int(value, _DEFAULT_MAX_WORKERS)))


# 未提交任务前也让 get_pool_status() 反映真实并发上限（监控据此算剩余容量）
_pool["max_workers"] = _max_workers()


def _ensure_executor(workers: int) -> ThreadPoolExecutor:
    """按需创建执行器；只有池内没有任务时才允许改变并发上限。调用方持有 _pool_lock。"""
    global _executor
    if _executor is None or (_pool["max_workers"] != workers and not _pool["tasks"]):
        if _executor is not None:
            _executor.shutdown(wait=False)
        _executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="crawler-pool")
        _pool["max_workers"] = workers
    return _executor


def _save_results_sync(results: list, db_url: str) -> dict:
    """Save list of dicts to PostgreSQL synchronously (called from thread).

    返回 {"saved": 实际入库数, "duplicates": 去重丢弃数}，供指标埋点使用；
    原来无返回值，调用处只按返回值取统计，不影响既有链路。
    """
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

    async def _async_save() -> dict:
        engine = create_async_engine(db_url, echo=False)
        Session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        saved = 0
        duplicates = 0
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
                    duplicates += 1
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
                saved += 1
            await session.commit()
        await engine.dispose()
        return {"saved": saved, "duplicates": duplicates}

    return asyncio.run(_async_save())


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


# 本地灾害主题词典：AI 接口不可用时的可解释降级规则（保留原名与原内容供兼容）
DISASTER_WORDS = (
    "地震", "暴雨", "洪水", "台风", "滑坡", "泥石流", "火灾", "内涝", "暴雪", "干旱",
    "塌方", "海啸", "高温", "寒潮", "山火", "灾情", "受灾", "救援", "应急", "预警",
    "震级", "余震", "积水", "溃堤", "避险", "转移", "伤亡", "失联", "灾后", "速报",
)
# 真实数据不只有灾害速报，也有官方通报与公开舆情话题；合并词表并去重，保持原有顺序
OPINION_WORDS = (
    "舆情", "热点", "热议", "讨论", "传播", "关注", "通报", "事件", "话题", "舆论",
    "风暴", "山火", "灾情", "速报",
)
# 热榜采集不局限于灾害：真实热搜正文带「热搜/榜单/话题」等词同样入库
from services.topic_service import GENERAL_TOPIC_WORDS
RELEVANCE_WORDS = tuple(dict.fromkeys(DISASTER_WORDS + OPINION_WORDS + GENERAL_TOPIC_WORDS))


def _local_relevance_filter(results: list, keyword: str) -> list:
    """不用大模型的规则过滤：正文命中灾害/舆情主题词才入库，理由可追溯。"""
    annotated = []
    for item in results:
        row = dict(item)
        content = str(row.get("content") or "")
        # 只用正文判定相关性：搜索关键词本身往往就含「地震」等词，
        # 若把关键词拼进待判定文本，任何噪声都会被误判为相关。
        passed = any(word in content for word in RELEVANCE_WORDS)
        row["ai_passed"] = passed
        row["ai_filter_reason"] = (
            f"本地规则：正文命中灾害/舆情主题词，关键词「{keyword}」（AI 接口不可用时的降级过滤）" if passed
            else "本地规则：正文未命中灾害/舆情主题词，判为噪声"
        )
        annotated.append(row)
    return annotated


def _annotate_results(raw_results: list, ai_api_key: str, ai_base_url: str,
                      ai_model: str, keyword: str = ""):
    """AI 优先、规则兜底；任何 AI 故障都不再导致「0 条入库」。

    keyword 由当前任务显式传入，并发任务之间不再共用全局 last_keyword。
    """
    key = (ai_api_key or "").strip()
    placeholder = not key or "replace-with" in key or key == "<empty>"
    if placeholder:
        logger.info("[CrawlerService] 未配置有效 AI 密钥，使用本地灾害/舆情主题规则过滤")
        return _local_relevance_filter(raw_results, keyword), "local"
    try:
        from services.ai_filter_service import AIFilter
        ai = AIFilter(base_url=ai_base_url, api_key=ai_api_key, model=ai_model)
        _, annotated = ai.filter_with_all(raw_results)
        return annotated, "ai"
    except Exception as exc:
        logger.warning("[CrawlerService] AI 过滤失败，降级为本地规则: %s", exc)
        return _local_relevance_filter(raw_results, keyword), "local"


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


def _build_http_crawler(base_kwargs: dict, pages: int, hot_limit: int):
    """构造 HttpCrawler；对方可能尚未支持分页/榜单上限参数，逐级降级保持兼容。"""
    from crawler.http_crawler import HttpCrawler

    # 新增的同名可选构造参数，两种命名都兼容；都不认识时退回旧签名
    for extra in ({"pages": pages, "hot_limit": hot_limit},
                  {"crawler_pages": pages, "crawler_hot_limit": hot_limit},
                  {}):
        try:
            return HttpCrawler(**base_kwargs, **extra)
        except TypeError as exc:
            logger.debug("[CrawlerService] HttpCrawler 构造参数不兼容，降级重试: %s", exc)
    raise RuntimeError("HttpCrawler 构造失败")


def _record_metrics(keyword: str, platform: str, *, collected: int, passed: int,
                    filtered: int, duplicates: int = 0, duration_seconds: float = 0.0,
                    engine: str = "http", error: str = "") -> None:
    """任务结束埋点；指标模块缺失或异常都不影响采集主链路。"""
    try:
        from services.metrics_service import record_job_result
        record_job_result(
            keyword, platform, collected=collected, passed=passed, filtered=filtered,
            duplicates=duplicates, duration_seconds=duration_seconds,
            engine=engine, error=error,
        )
    except Exception as exc:
        logger.debug("[CrawlerService] 指标埋点跳过: %s", exc)


def _crawler_thread(keyword: str, platform: str, max_results: int, db_url: str,
                    ai_api_key: str, ai_base_url: str, ai_model: str,
                    interactive_mode: bool = False, engine: str = "http",
                    http_timeout: float = 12.0, browser_fallback: bool = False,
                    custom_sources: Optional[dict] = None, fixture_path: str = "",
                    official_sources: Optional[list] = None, sleep_scale: float = 0.45,
                    pages: int = 3, hot_limit: int = 200):
    """单个采集任务；任务池状态由 _run_task 维护，各任务之间不共用互斥锁。"""
    import time as _time
    started = _time.time()
    _set_state(last_error=None, last_keyword=keyword,
               last_run=now_bjt().strftime("%Y-%m-%d %H:%M:%S"), last_engine=engine)
    raw_results: list = []
    source_errors: list = []
    engine_used = engine
    collected = 0
    passed_count = 0
    filtered_count = 0
    duplicates = 0
    job_error = ""

    try:
        logger.info("[CrawlerService] 开始采集: keyword=%s, platform=%s, engine=%s, interactive=%s",
                    keyword, platform, engine, interactive_mode)
        if engine == "http":
            crawler = _build_http_crawler(
                {
                    "timeout": http_timeout, "sleep_scale": sleep_scale,
                    "custom_sources": custom_sources, "fixture_path": fixture_path,
                    "official_sources": official_sources,
                },
                pages=pages, hot_limit=hot_limit,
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

        annotated, filter_mode = _annotate_results(raw_results, ai_api_key, ai_base_url, ai_model, keyword)
        _set_state(last_engine=engine_used, last_filter=filter_mode)

        # 每个任务独立入库并记录任务历史，统计中的去重丢弃数来自真实入库结果
        stats = _save_results_sync(annotated, db_url) or {}
        collected = _as_int(stats.get("saved", len(annotated)), len(annotated))
        duplicates = _as_int(stats.get("duplicates", 0), 0)
        _set_state(last_count=collected,
                   last_error="; ".join(source_errors[:2]) if source_errors else None)
        passed_count = sum(1 for row in annotated if row.get("ai_passed"))
        filtered_count = len(annotated) - passed_count
        logger.info("[CrawlerService] 数据保存完成，共 %d 条（通过 %d，过滤 %d，去重丢弃 %d，过滤方式 %s）",
                    collected, passed_count, filtered_count, duplicates, filter_mode)

        quality = round(passed_count / len(annotated) * 100, 1) if annotated else 0.0
        _record_job(db_url, keyword, platform, "completed", len(annotated),
                    passed_count, filtered_count,
                    _time.time() - started, quality, "；".join(source_errors[:2]))

        logger.info("[CrawlerService] 触发自动事件生成与预警求值...")
        _trigger_auto_event_generation_in_background(db_url)

    except Exception as e:
        job_error = str(e)
        _set_state(last_error=job_error)
        logger.error(f"[CrawlerService] 爬虫线程异常: {e}", exc_info=True)
        _record_job(db_url, keyword, platform, "failed", 0, 0, 0,
                    _time.time() - started, 0.0, str(e))
    finally:
        _record_metrics(keyword, platform, collected=collected, passed=passed_count,
                        filtered=filtered_count, duplicates=duplicates,
                        duration_seconds=_time.time() - started,
                        engine=engine_used, error=job_error)


def _thread_kwargs(keyword: str, platform: str, max_results: int, settings,
                   interactive_mode: bool) -> dict:
    """把配置展开成 _crawler_thread 的参数；全部用 getattr 保证旧 Settings 也能调用。"""
    return {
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
        "pages": _as_int(getattr(settings, "crawler_pages", 3), 3),
        "hot_limit": _as_int(getattr(settings, "crawler_hot_limit", 200), 200),
    }


def _run_task(task_id: str, kwargs: dict) -> None:
    """池内任务包装：维护任务状态，结束时释放槽位并更新 running 语义。"""
    with _pool_lock:
        info = _pool["tasks"].get(task_id)
        if info is not None:
            info["state"] = "running"
    try:
        _crawler_thread(**kwargs)
    except Exception as exc:
        logger.error("[CrawlerService] 任务 %s 异常: %s", task_id, exc, exc_info=True)
    finally:
        with _pool_lock:
            _pool["tasks"].pop(task_id, None)
            _state["running"] = bool(_pool["tasks"])


def _submit_task(keyword: str, platform: str, max_results: int, settings,
                 interactive_mode: bool = False) -> str:
    """向任务池提交单个任务，返回任务 id；池满返回空串。"""
    workers = _max_workers(settings)
    with _pool_lock:
        executor = _ensure_executor(workers)
        capacity = _pool["max_workers"]
        if len(_pool["tasks"]) >= capacity:
            logger.info("[CrawlerService] 任务池已满 (%d/%d)，拒绝: %s (%s)",
                        len(_pool["tasks"]), capacity, keyword, platform)
            return ""
        task_id = "crawl-" + uuid.uuid4().hex[:12]
        _pool["tasks"][task_id] = {
            "id": task_id,
            "keyword": keyword,
            "platform": platform,
            "started_at": now_bjt().strftime("%Y-%m-%d %H:%M:%S"),
            "state": "queued",
        }
        _state["running"] = True
        kwargs = _thread_kwargs(keyword, platform, max_results, settings, interactive_mode)

    try:
        executor.submit(_run_task, task_id, kwargs)
    except Exception as exc:
        logger.error("[CrawlerService] 任务提交失败: %s", exc)
        with _pool_lock:
            _pool["tasks"].pop(task_id, None)
            _state["running"] = bool(_pool["tasks"])
        return ""
    return task_id


def trigger_crawl(keyword: str, platform: str, max_results: int, settings, interactive_mode: bool = False) -> bool:
    """既有调用点（scheduler/monitor）保持 bool 返回值；池满时返回 False。"""
    return bool(_submit_task(keyword, platform, max_results, settings, interactive_mode))


def trigger_batch(keywords: list[str], platform: str, max_results: int, settings,
                  interactive_mode: bool = False) -> list[str]:
    """按 关键词×平台 展开、去重后批量提交，返回已提交的任务 id 列表。

    platform 为 all 时展开到微博/抖音/小红书；单个关键词失败或池满不影响其他任务。
    """
    platforms = BATCH_PLATFORMS if platform in ("", "all", None) else [str(platform)]
    pairs = []
    seen = set()
    for raw in keywords or []:
        keyword = str(raw or "").strip()
        if not keyword:
            continue
        for name in platforms:
            key = (keyword, name)
            if key in seen:
                continue
            seen.add(key)
            pairs.append(key)

    submitted: list[str] = []
    for keyword, name in pairs:
        try:
            task_id = _submit_task(keyword, name, max_results, settings, interactive_mode)
        except Exception as exc:
            logger.warning("[CrawlerService] 批量任务提交跳过 keyword=%s, platform=%s: %s",
                           keyword, name, exc)
            continue
        if task_id:
            submitted.append(task_id)
    return submitted
