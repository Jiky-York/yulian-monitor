"""
官方结构化数据源与微信公众号内容接入（可插拔）。

结项报告要求「接入气象局、地震局等官方机构的结构化数据」及微信公众号内容。
这些站点多数需要授权、Cookie 或只开放部分接口，因此这里做成可配置数据源：
- 默认启用公开地震速报（结构化 JSON）；
- 天气与公众号留有解析实现，默认关闭，可通过 OFFICIAL_SOURCES 打开；
- 所有失败都返回可读原因，不阻断热榜监控与采集主链路。
"""
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from crawler.http_client import HttpFetcher
from utils.datetime_utils import now_bjt

logger = logging.getLogger("MonitoringCrawler")

DEFAULT_OFFICIAL_SOURCES: List[Dict[str, Any]] = [
    {"name": "中国地震台网速报", "platform": "官方", "type": "earthquake",
     "url": "https://news.ceic.ac.cn/ajax/console/last30", "enabled": False},
    {"name": "中国天气网城市天气", "platform": "官方", "type": "weather",
     "url": "http://www.weather.com.cn/data/cityinfo/101010100.html", "enabled": False},
    {"name": "微信公众号检索", "platform": "微信", "type": "wechat",
     "url": "https://weixin.sogou.com/weixin?type=2&query={keyword}", "enabled": False},
]


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


class OfficialSourceClient:
    """把官方数据源统一转换成「热点信号」和「文章内容」两种结构。"""

    def __init__(self, fetcher: HttpFetcher, sources: Optional[List[Dict[str, Any]]] = None):
        self.fetcher = fetcher
        # 显式传空列表 = 关闭全部官方源；只有 None 才使用内置默认配置
        self.sources = DEFAULT_OFFICIAL_SOURCES if sources is None else sources

    @staticmethod
    def _article(platform: str, content: str, keyword: str, source: str,
                 url: str = "", publish_time: str = "") -> Dict[str, Any]:
        return {
            "platform": platform,
            "content": content[:5000],
            "keyword": keyword,
            "publish_time": (publish_time or now_bjt().strftime("%Y-%m-%d %H:%M:%S"))[:64],
            "ip_address": "官方来源",
            "likes": 0,
            "comments": 0,
            "shares": 0,
            "user_id": "",  # 合规：不采集个人标识
            "source_url": url,
            "crawl_time": now_bjt().strftime("%Y-%m-%d %H:%M:%S"),
            "source_name": source,
        }

    def _parse_earthquake(self, payload: Any, source: Dict[str, Any],
                          max_results: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        rows = payload if isinstance(payload, list) else (payload or {}).get("data") if isinstance(payload, dict) else []
        if isinstance(rows, dict):
            rows = rows.get("list") or rows.get("items") or []
        if not isinstance(rows, list):
            return [], []
        topics: List[Dict[str, Any]] = []
        articles: List[Dict[str, Any]] = []
        for row in rows[:max_results]:
            if not isinstance(row, dict):
                continue
            place = _text(row.get("LOCATION_C") or row.get("location") or row.get("place"))
            magnitude = _text(row.get("M") or row.get("magnitude") or "")
            when = _text(row.get("O_TIME") or row.get("time") or "")
            content = "官方速报：%s发生%s级地震（发震时刻 %s）" % (place or "未知地区", magnitude or "未知", when or "未提供")
            keyword = ("地震 %s" % place).strip()
            articles.append(self._article("官方", content, keyword, _text(source.get("name")),
                                          _text(source.get("url")), when))
            try:
                heat = float(magnitude) * 10000
            except ValueError:
                heat = 10000.0
            topics.append({
                "platform": "官方", "keyword": keyword, "heat": max(heat, 10000.0),
                "rank": len(topics) + 1, "url": _text(source.get("url")),
                "source": "official", "signal": "earthquake", "place": place, "magnitude": magnitude,
            })
        return topics, articles

    def _parse_weather(self, payload: Any, source: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        info = payload.get("weatherinfo") if isinstance(payload, dict) else None
        if not isinstance(info, dict):
            return [], []
        city = _text(info.get("city"))
        content = "官方天气：%s %s，气温 %s ~ %s" % (
            city, _text(info.get("weather")), _text(info.get("temp2")), _text(info.get("temp1")))
        keyword = "天气 %s" % city
        articles = [self._article("官方", content, keyword, _text(source.get("name")), _text(source.get("url")))]
        return [], articles

    def _parse_wechat(self, html: str, source: Dict[str, Any], keyword: str,
                      max_results: int) -> List[Dict[str, Any]]:
        # 公众号检索结果页：只抽取公开标题与摘要，不采集账号个人信息
        titles = re.findall(r"<h3[^>]*>(.*?)</h3>", html, flags=re.S | re.I)
        articles = []
        for raw in titles[:max_results]:
            title = re.sub(r"<[^>]+>", "", raw)
            title = re.sub(r"\s+", " ", title).strip()
            if title:
                articles.append(self._article("微信", title, keyword, _text(source.get("name"))))
        return articles

    def collect(self, keyword: str = "", max_results: int = 10
                ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
        """返回 (热点信号, 文章, 错误原因)。热点信号可参与阈值监控。"""
        topics: List[Dict[str, Any]] = []
        articles: List[Dict[str, Any]] = []
        errors: List[str] = []
        for source in self.sources:
            if not source.get("enabled"):
                continue
            url = _text(source.get("url"))
            if "{keyword}" in url:
                url = url.replace("{keyword}", keyword)
            if not url:
                continue
            kind = _text(source.get("type"))
            name = _text(source.get("name")) or kind
            if kind == "wechat":
                html, err = self.fetcher.get_text(url)
                if err:
                    errors.append(f"{name}: {err}")
                    continue
                articles.extend(self._parse_wechat(html or "", source, keyword, max_results))
                continue
            payload, err = self.fetcher.get_json(url)
            if err:
                errors.append(f"{name}: {err}")
                continue
            if kind == "earthquake":
                new_topics, new_articles = self._parse_earthquake(payload, source, max_results)
            elif kind == "weather":
                new_topics, new_articles = self._parse_weather(payload, source)
            else:
                new_topics, new_articles = [], []
            topics.extend(new_topics)
            articles.extend(new_articles)
        return topics[:50], articles[:max_results], errors
