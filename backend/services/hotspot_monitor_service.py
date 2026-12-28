"""
热点流量阈值监控：流量超阈值 -> 自动发起一次定向采集。

这是「优化数据爬取方式」的核心：不再定时盲爬，而是先用轻量 HTTP 请求读取
各平台热榜/官方速报，计算流量指数（平台热度 + 增长加速度 + 排名加成），
并按确定性规则给每个热搜打上中文话题分类；只有超过阈值才触发一次真正的
关键词采集，减少无效请求。MONITOR_TOPIC_SCOPE=all 时所有话题都可触发，
设为 disaster 则退回「仅灾害词命中」的旧行为。

复用 services/scheduler_service.py 的 APScheduler 调度器与
services/crawler_service.py 的 trigger_crawl 链路，不新增数据库表。
"""
import logging
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import get_settings
from services.topic_service import classify_topic, category_counts

logger = logging.getLogger("MonitoringCrawler")

JOB_ID = "hotspot-monitor"
_lock = threading.Lock()
_state: Dict[str, Any] = {
    "enabled": True,
    "running": False,       # 调度任务是否已注册
    "checking": False,      # 是否正在执行一轮检查
    "interval_minutes": 5,
    "threshold": 10000.0,
    "max_triggers": 3,
    "cooldown_minutes": 30,
    "topic_scope": "all",
    "keywords": [],
    "last_check": None,
    "last_error": None,
    "hits": [],            # 最近一轮热点快照
    "triggers": [],        # 最近触发的采集任务
    "source_errors": [],
}
_last_heat: Dict[str, float] = {}
_last_trigger: Dict[str, float] = {}


def _load_settings() -> None:
    cfg = get_settings()
    _state["enabled"] = bool(cfg.monitor_enabled)
    _state["interval_minutes"] = max(1, int(cfg.monitor_interval_minutes))
    _state["threshold"] = float(cfg.monitor_hot_threshold)
    _state["max_triggers"] = max(1, int(cfg.monitor_max_triggers))
    _state["cooldown_minutes"] = max(1, int(cfg.monitor_cooldown_minutes))
    _state["keywords"] = cfg.monitor_keywords_list
    _state["topic_scope"] = "disaster" if str(cfg.monitor_topic_scope).lower() == "disaster" else "all"


def _pool_snapshot() -> Dict[str, Any]:
    """读取采集任务池状态；服务尚未就绪时返回空字典，不影响旧字段。"""
    try:
        from services.crawler_service import get_pool_status
        return get_pool_status() or {}
    except Exception:
        return {}


def get_status() -> Dict[str, Any]:
    """给前端仪表盘用的状态快照（保留所有旧字段，额外附带 pool）。"""
    return {
        "enabled": _state["enabled"],
        "running": _state["running"],
        "checking": _state["checking"],
        "interval_minutes": _state["interval_minutes"],
        "threshold": _state["threshold"],
        "max_triggers": _state["max_triggers"],
        "cooldown_minutes": _state["cooldown_minutes"],
        "keywords": list(_state["keywords"]),
        "topic_scope": _state["topic_scope"],
        "topic_counts": category_counts(list(_state["hits"])),
        "last_check": _state["last_check"],
        "last_error": _state["last_error"],
        "hits": list(_state["hits"])[:20],
        "triggers": list(_state["triggers"])[-20:],
        "source_errors": list(_state["source_errors"])[:10],
        "pool": _pool_snapshot(),
    }


def get_topics() -> List[Dict[str, Any]]:
    return list(_state["hits"])


def _disaster_match(keyword: str) -> bool:
    words = _state["keywords"]
    if not words:
        return True
    return any(w in keyword for w in words)


def _traffic_index(topic: Dict[str, Any]) -> float:
    """流量指数 = 平台热度 + 增长加速度 + 榜单排名加成（可解释、非黑盒）。"""
    heat = float(topic.get("heat") or 0)
    key = f"{topic.get('platform')}:{topic.get('keyword')}"
    previous = _last_heat.get(key)
    growth = max(0.0, heat - previous) * 0.35 if previous is not None else 0.0
    rank = int(topic.get("rank") or 50)
    rank_bonus = max(0, 10 - rank) * 50.0
    return round(heat + growth + rank_bonus, 1)


def _collect_topics() -> tuple:
    """只做轻量 HTTP 探测，不启动浏览器。"""
    from crawler.http_crawler import HttpCrawler
    cfg = get_settings()
    crawler = HttpCrawler(
        timeout=cfg.crawler_http_timeout,
        sleep_scale=cfg.crawler_sleep_scale,
        custom_sources=cfg.http_sources_map,
        fixture_path=cfg.crawler_fixture_path,
        official_sources=cfg.official_sources_list,
    )
    try:
        topics = crawler.fetch_hot_topics("all")
        return topics, list(crawler.last_errors)
    finally:
        crawler.close()


def _dispatch_hits(hits: List[Dict[str, Any]]) -> List[tuple]:
    """把一批命中热点一次投递到采集任务池，返回 [(hit, task_id), ...]。

    按平台分组调用 trigger_batch，避免把单个热点再展开成多个平台任务；
    旧版采集服务没有批量接口时退回逐个 trigger_crawl。
    """
    try:
        from services.crawler_service import trigger_batch
    except ImportError:
        trigger_batch = None

    if trigger_batch is not None:
        cfg = get_settings()
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for hit in hits:
            groups.setdefault(str(hit.get("platform") or "all"), []).append(hit)
        dispatched: List[tuple] = []
        for name, group in groups.items():
            try:
                ids = trigger_batch([str(h.get("keyword") or "") for h in group], name, 20, cfg)
            except Exception as exc:
                logger.warning("[HotspotMonitor] 批量投递失败 (%s): %s", name, exc)
                continue
            # trigger_batch 按输入顺序提交，池满时返回前缀 id 列表
            for hit, task_id in zip(group, ids):
                dispatched.append((hit, task_id))
        return dispatched

    from services.crawler_service import trigger_crawl
    dispatched = []
    for hit in hits:
        try:
            started = trigger_crawl(hit["keyword"], hit["platform"], 20, get_settings())
        except Exception as exc:
            logger.warning("[HotspotMonitor] 触发采集失败: %s", exc)
            continue
        if started:
            dispatched.append((hit, ""))
    return dispatched


def check_once(force: bool = False) -> Dict[str, Any]:
    """执行一轮检查；force=True 时忽略 enabled 状态（供手工触发接口使用）。"""
    if not _lock.acquire(blocking=False):
        logger.debug("[HotspotMonitor] 上一轮检查尚未结束，跳过")
        return {"skipped": True, "reason": "上一轮检查尚未结束"}
    _state["checking"] = True
    try:
        if not force and not _state["enabled"]:
            return {"skipped": True, "reason": "监控已关闭"}
        topics, errors = _collect_topics()
        _state["source_errors"] = errors
        _state["last_error"] = "; ".join(errors[:3]) if errors else None
        _state["last_check"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        hits: List[Dict[str, Any]] = []
        for topic in topics:
            index = _traffic_index(topic)
            key = f"{topic.get('platform')}:{topic.get('keyword')}"
            _last_heat[key] = float(topic.get("heat") or 0)
            hits.append({
                "platform": topic.get("platform"),
                "keyword": topic.get("keyword"),
                "heat": topic.get("heat"),
                "rank": topic.get("rank"),
                "traffic_index": index,
                "disaster": _disaster_match(str(topic.get("keyword") or "")),
                "topic": classify_topic(str(topic.get("keyword") or "")),
                "over_threshold": index >= float(_state["threshold"]),
                "source": topic.get("source", "http"),
                "url": str(topic.get("url") or ""),
            })
        hits.sort(key=lambda x: x["traffic_index"], reverse=True)
        _state["hits"] = hits[:50]

        triggered: List[Dict[str, Any]] = []
        # 全领域模式：只按流量阈值触发；灾害模式：额外要求命中灾害词
        candidates = [h for h in hits if h["over_threshold"]
                      and (_state["topic_scope"] == "all" or h["disaster"])]
        # 按任务池剩余容量决定本轮可投递数量；不再因为「已有一个任务在跑」而整体中止
        pool = _pool_snapshot()
        capacity = max(0, int(pool.get("max_workers") or 0) - int(pool.get("active") or 0)) if pool \
            else int(_state["max_triggers"])
        limit = max(0, min(int(_state["max_triggers"]), capacity))
        selected: List[Dict[str, Any]] = []
        seen = set()
        for hit in candidates:
            if len(selected) >= limit:
                break
            key = f"{hit['platform']}:{hit['keyword']}"
            if key in seen:
                continue
            elapsed = time.time() - _last_trigger.get(key, 0)
            if elapsed < _state["cooldown_minutes"] * 60:
                continue
            seen.add(key)
            selected.append(hit)
        try:
            dispatched = _dispatch_hits(selected)
        except Exception as exc:
            logger.warning("[HotspotMonitor] 批量投递异常: %s", exc)
            dispatched = []
        for hit, task_id in dispatched:
            key = f"{hit['platform']}:{hit['keyword']}"
            _last_trigger[key] = time.time()
            record = {
                "keyword": hit["keyword"], "platform": hit["platform"],
                "traffic_index": hit["traffic_index"], "threshold": _state["threshold"],
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "task_id": task_id,
            }
            triggered.append(record)
            _state["triggers"].append(record)
            _state["triggers"] = _state["triggers"][-50:]
            logger.info("[HotspotMonitor] 流量指数 %.1f >= %.1f，自动采集: %s (%s), task=%s",
                        hit["traffic_index"], _state["threshold"], hit["keyword"],
                        hit["platform"], task_id)
        return {
            "skipped": False, "checked_at": _state["last_check"],
            "topics": len(hits), "threshold": _state["threshold"],
            "over_threshold": len(candidates), "triggered": triggered,
            "source_errors": errors,
        }
    except Exception as exc:
        _state["last_error"] = str(exc)
        logger.error("[HotspotMonitor] 检查异常: %s", exc, exc_info=True)
        return {"skipped": False, "error": str(exc)}
    finally:
        _state["checking"] = False
        _lock.release()


def _restart_job() -> None:
    from apscheduler.triggers.interval import IntervalTrigger
    from services.scheduler_service import get_scheduler
    scheduler = get_scheduler()
    try:
        if scheduler.get_job(JOB_ID):
            scheduler.remove_job(JOB_ID)
    except Exception:
        pass
    if not _state["enabled"]:
        _state["running"] = False
        return
    scheduler.add_job(
        func=check_once,
        trigger=IntervalTrigger(minutes=int(_state["interval_minutes"])),
        id=JOB_ID, name="热点流量阈值监控", replace_existing=True,
        max_instances=1, coalesce=True,
    )
    _state["running"] = True
    logger.info("[HotspotMonitor] 监控已启动，间隔 %s 分钟，阈值 %.1f",
                _state["interval_minutes"], _state["threshold"])


def start_monitor() -> bool:
    _load_settings()
    try:
        _restart_job()
        return bool(_state["enabled"])
    except Exception as exc:
        _state["last_error"] = str(exc)
        logger.error("[HotspotMonitor] 启动失败: %s", exc)
        return False


def stop_monitor() -> bool:
    try:
        from services.scheduler_service import get_scheduler
        scheduler = get_scheduler()
        if scheduler.get_job(JOB_ID):
            scheduler.remove_job(JOB_ID)
    except Exception as exc:
        logger.warning("[HotspotMonitor] 停止任务失败: %s", exc)
    _state["running"] = False
    _state["enabled"] = False
    return True


def update_config(**kwargs: Any) -> Dict[str, Any]:
    """运行时调整阈值/间隔/关键词（不写 .env，重启后回到配置值）。"""
    allowed = {
        "enabled": bool, "interval_minutes": int, "threshold": float,
        "max_triggers": int, "cooldown_minutes": int,
    }
    changed = []
    for key, caster in allowed.items():
        if key not in kwargs or kwargs[key] is None:
            continue
        try:
            value = caster(kwargs[key])
        except (TypeError, ValueError):
            continue
        if key == "interval_minutes":
            value = max(1, value)
        if key in ("threshold", "max_triggers", "cooldown_minutes"):
            value = max(1, value)
        _state[key] = value
        changed.append(key)
    if "keywords" in kwargs and kwargs["keywords"] is not None:
        raw = kwargs["keywords"]
        words = raw if isinstance(raw, list) else [w.strip() for w in str(raw).split(",")]
        _state["keywords"] = [str(w).strip() for w in words if str(w).strip()]
        changed.append("keywords")
    if changed:
        _restart_job()
    return {"changed": changed, "status": get_status()}
