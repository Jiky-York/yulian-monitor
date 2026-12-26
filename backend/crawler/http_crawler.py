"""
纯 HTTP 采集器：与 RealDataCrawler 保持同样的调用方式，但不需要浏览器。

对外接口：
- direct_search(keyword, platform, max_results, pages) -> 统一结构文章列表
- fetch_hot_topics(platform, hot_limit) -> 统一结构热点列表（供流量阈值监控使用）
- close()
"""
import logging
from typing import Any, Dict, List, Optional

from crawler.http_client import HttpFetcher
from crawler import http_sources
from crawler.official_sources import OfficialSourceClient

logger = logging.getLogger("MonitoringCrawler")


class HttpCrawler:
    """HTTP 优先采集器；平台接口失败时返回空列表并记录原因，绝不抛异常。"""

    def __init__(self, timeout: float = 12.0, sleep_scale: float = 0.45,
                 custom_sources: Optional[Dict[str, Any]] = None,
                 fixture_path: str = "", official_sources: Optional[List[Dict[str, Any]]] = None,
                 pages: int = 3, hot_limit: int = 200):
        self.fetcher = HttpFetcher(timeout=timeout, sleep_scale=sleep_scale)
        self.custom_sources = custom_sources or {}
        self.fixture_path = fixture_path or ""
        self.official = OfficialSourceClient(self.fetcher, official_sources)
        self.pages = max(1, int(pages or 3))
        self.hot_limit = max(1, int(hot_limit or 200))
        self.last_errors: List[str] = []
        # 供指标层读取：每源解析条数等统计
        self.last_stats: Dict[str, Any] = {}

    def _set_stats(self, kind: str, rows: List[Dict[str, Any]]) -> None:
        counts: Dict[str, int] = {}
        for row in rows:
            source = str(row.get("platform") or "unknown")
            counts[source] = counts.get(source, 0) + 1
        self.last_stats = {
            "type": kind, "total": len(rows), "sources": counts,
            "pages": self.pages, "hot_limit": self.hot_limit,
        }

    def fetch_hot_topics(self, platform: str = "all",
                         hot_limit: Optional[int] = None) -> List[Dict[str, Any]]:
        limit = self.hot_limit if hot_limit is None else max(1, int(hot_limit or self.hot_limit))
        topics, errors = http_sources.fetch_hot_topics(
            self.fetcher, platform=platform, custom=self.custom_sources,
            fixture_path=self.fixture_path, hot_limit=limit,
        )
        official_topics, _, official_errors = self.official.collect()
        self.last_errors = errors + official_errors
        if platform in ("", "all", "官方"):
            topics = official_topics + topics
        for err in self.last_errors:
            logger.warning("[HttpCrawler] 数据源不可用: %s", err)
        self._set_stats("hot", topics)
        return topics

    def direct_search(self, keyword: str, platform: str = "all",
                      max_results: int = 10,
                      pages: Optional[int] = None) -> List[Dict[str, Any]]:
        page_cap = self.pages if pages is None else max(1, int(pages or self.pages))
        results, errors = http_sources.fetch_search_results(
            self.fetcher, keyword=keyword, platform=platform,
            max_results=max_results, custom=self.custom_sources,
            fixture_path=self.fixture_path, pages=page_cap,
        )
        _, official_articles, official_errors = self.official.collect(keyword, max_results)
        if platform in ("", "all", "官方", "微信"):
            results = official_articles + results
        self.last_errors = errors + official_errors
        for err in self.last_errors:
            logger.warning("[HttpCrawler] 采集数据源不可用: %s", err)
        logger.info("[HttpCrawler] HTTP 采集完成: keyword=%s, platform=%s, 有效条目=%d",
                    keyword, platform, len(results))
        results = results[:max_results]
        self._set_stats("search", results)
        return results

    def close(self) -> None:
        self.fetcher.close()
