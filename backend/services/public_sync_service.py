"""
真实公开数据源批量同步（USGS / NASA EONET / HN Algolia / GDELT / 新浪 RSS）。

只在显式 bulk=True 时才请求带 bulk 标记的大体量官方源，并与公开舆情源合并，
统一走 AI/本地规则标注、去重入库、指标埋点与后台事件/预警闭环。
所有数据都来自真实公开接口，不生成任何演示 / 合成数据；单源失败只记入 errors。
"""
import logging
import threading
import time
from typing import Any, Dict, List, Optional

from config import get_settings
from crawler.http_client import HttpFetcher
from crawler.official_sources import OfficialSourceClient
from crawler.public_opinion_sources import collect_public_opinion
from services.crawler_service import (
    _annotate_results,
    _save_results_sync,
    _trigger_auto_event_generation_in_background,
)

logger = logging.getLogger("MonitoringCrawler")

# 同步是阻塞耗时操作，同时只允许一轮，重复调用立即返回 skipped
_SYNC_LOCK = threading.Lock()
_MIN_LIMIT = 1
_MAX_LIMIT = 5000


def _clamp_limit(value: Optional[int], default: int) -> int:
    try:
        limit = int(default if value is None else value)
    except (TypeError, ValueError, OverflowError):
        limit = int(default)
    return max(_MIN_LIMIT, min(_MAX_LIMIT, limit))


def _result(skipped: bool = False, collected: int = 0, saved: int = 0,
            duplicates: int = 0, passed: int = 0, filtered: int = 0,
            topics: int = 0, errors: Optional[List[str]] = None,
            duration_seconds: float = 0.0, reason: str = "") -> Dict[str, Any]:
    if skipped:
        return {"skipped": True, "reason": reason or "同步进行中"}
    return {
        "skipped": False,
        "collected": collected,
        "saved": saved,
        "duplicates": duplicates,
        "passed": passed,
        "filtered": filtered,
        "topics": topics,
        "errors": list(errors or [])[:6],
        "duration_seconds": duration_seconds,
    }


def sync_public_sources(official_limit: Optional[int] = None,
                        opinion_limit: Optional[int] = None) -> dict:
    """同步真实公开数据源并返回本轮统计；任何异常都不抛给调用方。"""
    if not _SYNC_LOCK.acquire(blocking=False):
        return _result(skipped=True)

    started = time.time()
    errors: List[str] = []
    fetcher: Optional[HttpFetcher] = None
    collected = saved = duplicates = passed = filtered = 0
    topic_count = 0
    duration = 0.0
    try:
        cfg = get_settings()
        official_limit = _clamp_limit(official_limit, cfg.official_sync_limit)
        opinion_limit = _clamp_limit(opinion_limit, cfg.opinion_sync_limit)
        fetcher = HttpFetcher(timeout=max(30.0, cfg.crawler_http_timeout),
                              sleep_scale=0.0)
        topics: List[Dict[str, Any]] = []
        articles: List[Dict[str, Any]] = []

        try:
            official = OfficialSourceClient(fetcher, cfg.official_sources_list or None)
            new_topics, new_articles, errs = official.collect("", official_limit, bulk=True)
            topics.extend(new_topics or [])
            articles.extend(new_articles or [])
            errors.extend(errs or [])
        except Exception as exc:
            errors.append("官方源: 同步失败 %s: %s" % (type(exc).__name__, exc))
            logger.warning("[PublicSync] 官方源同步失败: %s", exc)

        try:
            new_articles, errs = collect_public_opinion(
                fetcher, cfg.public_opinion_sources_list or None, opinion_limit)
            articles.extend(new_articles or [])
            errors.extend(errs or [])
        except Exception as exc:
            errors.append("舆情源: 同步失败 %s: %s" % (type(exc).__name__, exc))
            logger.warning("[PublicSync] 舆情源同步失败: %s", exc)

        topic_count = len(topics)
        try:
            annotated, _filter_mode = _annotate_results(
                articles, cfg.ai_api_key, cfg.ai_base_url, cfg.ai_model, "")
        except Exception as exc:
            errors.append("相关性标注失败 %s: %s" % (type(exc).__name__, exc))
            logger.warning("[PublicSync] 相关性标注失败: %s", exc)
            annotated = []

        collected = len(annotated)
        passed = sum(1 for row in annotated if row.get("ai_passed"))
        filtered = collected - passed

        try:
            stats = _save_results_sync(annotated, cfg.database_url) or {}
            saved = int(stats.get("saved", 0) or 0)
            duplicates = int(stats.get("duplicates", 0) or 0)
        except Exception as exc:
            errors.append("入库失败 %s: %s" % (type(exc).__name__, exc))
            logger.warning("[PublicSync] 入库失败: %s", exc)

        duration = round(time.time() - started, 2)
        try:
            from services.metrics_service import record_job_result
            record_job_result(
                "公开数据源同步", "公开源",
                collected=collected, passed=passed, filtered=filtered,
                duplicates=duplicates, duration_seconds=duration,
                engine="http", error="; ".join(errors[:2]),
            )
        except Exception as exc:  # 指标模块导入/埋点失败不影响主流程
            logger.debug("[PublicSync] 指标埋点跳过: %s", exc)

        try:
            _trigger_auto_event_generation_in_background(cfg.database_url)
        except Exception as exc:
            errors.append("后台事件生成触发失败 %s: %s" % (type(exc).__name__, exc))
            logger.warning("[PublicSync] 后台事件生成触发失败: %s", exc)
    except Exception as exc:
        errors.append("公开数据源同步失败 %s: %s" % (type(exc).__name__, exc))
        logger.warning("[PublicSync] 同步失败: %s", exc)
    finally:
        if fetcher is not None:
            try:
                fetcher.close()
            except Exception:
                pass
        _SYNC_LOCK.release()

    if not duration:
        duration = round(time.time() - started, 2)
    return _result(collected=collected, saved=saved, duplicates=duplicates,
                   passed=passed, filtered=filtered, topics=topic_count,
                   errors=errors, duration_seconds=duration)
