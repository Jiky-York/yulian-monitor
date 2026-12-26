"""
纯 HTTP 采集器：与 RealDataCrawler 保持同样的调用方式，但不需要浏览器。

对外接口：
- direct_search(keyword, platform, max_results) -> 统一结构文章列表
- fetch_hot_topics(platform) -> 统一结构热点列表（供流量阈值监控使用）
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
                 fixture_path: str = "", official_sources: Optional[List[Dict[str, Any]]] = None):
        self.fetcher = HttpFetcher(timeout=timeout, sleep_scale=sleep_scale)
        self.custom_sources = custom_sources or {}
        self.fixture_path = fixture_path or ""
        self.official = OfficialSourceClient(self.fetcher, official_sources)
        self.last_errors: List[str] = []

    def fetch_hot_topics(self, platform: str = "all") -> List[Dict[str, Any]]:
        topics, errors = http_sources.fetch_hot_topics(
            self.fetcher, platform=platform, custom=self.custom_sources,
            fixture_path=self.fixture_path,
        )
        official_topics, _, official_errors = self.official.collect()
        self.last_errors = errors + official_errors
        if platform in ("", "all", "官方"):
            topics = official_topics + topics
        for err in self.last_errors:
            logger.warning("[HttpCrawler] 数据源不可用: %s", err)
        return topics

    def direct_search(self, keyword: str, platform: str = "all",
                      max_results: int = 10) -> List[Dict[str, Any]]:
        results, errors = http_sources.fetch_search_results(
            self.fetcher, keyword=keyword, platform=platform,
            max_results=max_results, custom=self.custom_sources,
            fixture_path=self.fixture_path,
        )
        _, official_articles, official_errors = self.official.collect(keyword, max_results)
        if platform in ("", "all", "官方", "微信"):
            results = official_articles + results
        self.last_errors = errors + official_errors
        for err in self.last_errors:
            logger.warning("[HttpCrawler] 采集数据源不可用: %s", err)
        logger.info("[HttpCrawler] HTTP 采集完成: keyword=%s, platform=%s, 有效条目=%d",
                    keyword, platform, len(results))
        return results[:max_results]

    def close(self) -> None:
        self.fetcher.close()
