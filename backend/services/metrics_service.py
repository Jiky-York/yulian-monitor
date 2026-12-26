"""
采集吞吐与数据源健康指标（只统计真实请求与真实结果，不生成演示数字）。

内存中的有界环形缓冲，进程重启即清零；用于回答「为什么采集量级小」：
请求数、成功率、解析条数、入库条数、去重丢弃数、各数据源最近错误与耗时。
所有函数都保证不抛异常，埋点失败绝不影响采集链路。
"""
import logging
import threading
import time
from collections import deque
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger("MonitoringCrawler")

_MAX_REQUESTS = 1000
_MAX_JOBS = 200
_WINDOW_MINUTES = 60

_lock = threading.Lock()
_requests: deque = deque(maxlen=_MAX_REQUESTS)
_jobs: deque = deque(maxlen=_MAX_JOBS)
_started_at = time.time()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def record_request(source: str, url: str, ok: bool, items: int = 0,
                   elapsed_ms: float = 0.0, error: str = "") -> None:
    """记录一次数据源请求/解析结果。"""
    try:
        with _lock:
            _requests.append({
                "ts": time.time(),
                "time": _now(),
                "source": str(source or "unknown"),
                "url": str(url or "")[:300],
                "ok": bool(ok),
                "items": max(0, int(items or 0)),
                "elapsed_ms": round(float(elapsed_ms or 0), 1),
                "error": str(error or "")[:300],
            })
    except Exception as exc:
        logger.debug("[Metrics] 请求埋点跳过: %s", exc)


def record_job_result(keyword: str, platform: str, *, collected: int,
                      passed: int, filtered: int, duplicates: int = 0,
                      duration_seconds: float = 0.0, engine: str = "http",
                      error: str = "") -> None:
    """记录一次采集任务的产出，含去重丢弃量。"""
    try:
        with _lock:
            _jobs.append({
                "ts": time.time(),
                "time": _now(),
                "keyword": str(keyword or ""),
                "platform": str(platform or ""),
                "collected": max(0, int(collected or 0)),
                "passed": max(0, int(passed or 0)),
                "filtered": max(0, int(filtered or 0)),
                "duplicates": max(0, int(duplicates or 0)),
                "duration_seconds": round(float(duration_seconds or 0), 2),
                "engine": str(engine or "http"),
                "error": str(error or "")[:300],
            })
    except Exception as exc:
        logger.debug("[Metrics] 任务埋点跳过: %s", exc)


def _pool_status() -> Dict[str, Any]:
    try:
        from services.crawler_service import get_pool_status
        return get_pool_status() or {}
    except Exception:
        return {}


def _window(rows, minutes: int = _WINDOW_MINUTES):
    cutoff = time.time() - minutes * 60
    return [r for r in rows if r.get("ts", 0) >= cutoff]


def get_metrics() -> Dict[str, Any]:
    """给前端仪表盘用的指标快照（字段稳定、无数据时为 0/空数组）。"""
    try:
        with _lock:
            requests_snapshot = list(_requests)
            jobs_snapshot = list(_jobs)
        recent_requests = _window(requests_snapshot)
        recent_jobs = _window(jobs_snapshot)

        total = len(recent_requests)
        success = sum(1 for r in recent_requests if r["ok"])
        items = sum(r["items"] for r in recent_requests)
        avg_ms = round(sum(r["elapsed_ms"] for r in recent_requests) / total, 1) if total else 0.0
        collected = sum(j["collected"] for j in recent_jobs)
        duplicates = sum(j["duplicates"] for j in recent_jobs)
        passed = sum(j["passed"] for j in recent_jobs)

        by_source: Dict[str, Dict[str, Any]] = {}
        for row in recent_requests:
            name = row["source"]
            entry = by_source.setdefault(name, {
                "name": name, "requests": 0, "success": 0, "items": 0,
                "total_ms": 0.0, "last_error": "", "last_time": "",
            })
            entry["requests"] += 1
            entry["success"] += 1 if row["ok"] else 0
            entry["items"] += row["items"]
            entry["total_ms"] += row["elapsed_ms"]
            entry["last_time"] = row["time"]
            if row["error"]:
                entry["last_error"] = row["error"]
        sources: List[Dict[str, Any]] = []
        for entry in by_source.values():
            n = entry["requests"]
            sources.append({
                "name": entry["name"],
                "requests": n,
                "success": entry["success"],
                "items": entry["items"],
                "avg_ms": round(entry["total_ms"] / n, 1) if n else 0.0,
                "success_rate": round(entry["success"] / n * 100, 1) if n else 0.0,
                "last_error": entry["last_error"],
                "last_time": entry["last_time"],
            })
        sources.sort(key=lambda s: s["requests"], reverse=True)

        # 近 10 分钟按分钟的入库吞吐，便于观察趋势（真实任务记录聚合）
        now = time.time()
        throughput = []
        for i in range(9, -1, -1):
            start = now - (i + 1) * 60
            end = now - i * 60
            label = datetime.fromtimestamp(end).strftime("%H:%M")
            minute_jobs = [j for j in jobs_snapshot if start <= j["ts"] < end]
            throughput.append({
                "minute": label,
                "articles": sum(j["collected"] for j in minute_jobs),
                "tasks": len(minute_jobs),
            })

        return {
            "generated_at": _now(),
            "window_minutes": _WINDOW_MINUTES,
            "uptime_seconds": int(now - _started_at),
            "summary": {
                "requests": total,
                "success": success,
                "success_rate": round(success / total * 100, 1) if total else 0.0,
                "items": items,
                "avg_ms": avg_ms,
                "tasks": len(recent_jobs),
                "articles_saved": collected,
                "duplicates_skipped": duplicates,
                "ai_passed": passed,
            },
            "sources": sources,
            "recent_jobs": [
                {k: v for k, v in j.items() if k != "ts"} for j in jobs_snapshot[-20:][::-1]
            ],
            "throughput": throughput,
            "pool": _pool_status(),
        }
    except Exception as exc:
        logger.warning("[Metrics] 指标聚合失败: %s", exc)
        return {
            "generated_at": _now(), "window_minutes": _WINDOW_MINUTES,
            "summary": {"requests": 0, "success": 0, "success_rate": 0.0, "items": 0,
                        "avg_ms": 0.0, "tasks": 0, "articles_saved": 0,
                        "duplicates_skipped": 0, "ai_passed": 0},
            "sources": [], "recent_jobs": [], "throughput": [], "pool": {},
        }
