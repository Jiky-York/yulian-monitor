"""
官方结构化数据源与微信公众号内容接入（可插拔）。

结项报告要求「接入气象局、地震局等官方机构的结构化数据」及微信公众号内容。
这些站点多数需要授权、Cookie 或只开放部分接口，因此这里做成可配置数据源：
- 默认启用公开地震速报（结构化 JSON）；
- 天气与公众号留有解析实现，默认关闭，可通过 OFFICIAL_SOURCES 打开；
- USGS 近一月地震目录与 NASA EONET 开放事件为真实官方结构化源，标记 bulk=True，
  仅在显式 bulk=True 时访问，避免热榜探测/关键词搜索反复下载大文件；
- 所有失败都返回可读原因，不阻断热榜监控与采集主链路。
"""
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from crawler.http_client import HttpFetcher
from utils.datetime_utils import now_bjt

logger = logging.getLogger("MonitoringCrawler")

DEFAULT_OFFICIAL_SOURCES: List[Dict[str, Any]] = [
    # 境内权威公开预警：中央气象台预警信号列表，标题自带真实中文地名与发布时间
    {"name": "中央气象台气象预警", "platform": "官方", "type": "nmc_alarm",
     "url": "https://www.nmc.cn/rest/findAlarm?pageNo=1&pageSize=100",
     "enabled": True, "bulk": True},
    {"name": "中国地震台网速报", "platform": "官方", "type": "earthquake",
     "url": "https://news.ceic.ac.cn/ajax/console/last30", "enabled": False},
    {"name": "中国天气网城市天气", "platform": "官方", "type": "weather",
     "url": "http://www.weather.com.cn/data/cityinfo/101010100.html", "enabled": False},
    {"name": "微信公众号检索", "platform": "微信", "type": "wechat",
     "url": "https://weixin.sogou.com/weixin?type=2&query={keyword}", "enabled": False},
    {"name": "USGS 近一月地震目录", "platform": "官方", "type": "usgs",
     "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_month.geojson",
     "enabled": True, "bulk": True},
    {"name": "NASA EONET 开放灾害事件", "platform": "官方", "type": "eonet",
     "url": "https://eonet.gsfc.nasa.gov/api/v3/events?limit=1000&status=open",
     "enabled": True, "bulk": True},
]

# EONET 类别 id/title 归一化后对应的中文灾害词；保证正文命中本地灾害主题词典
EONET_CATEGORY_ZH: Dict[str, str] = {
    "wildfires": "山火",
    "volcanoes": "火山灾情",
    "severestorms": "暴雨风暴",
    "sealakeice": "海冰灾情",
    "seaandlakeice": "海冰灾情",
}


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _limit(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _epoch_ms_to_utc(value: Any) -> Tuple[str, str]:
    """USGS epoch 毫秒 -> (UTC 的 %Y-%m-%d %H:%M:%S, ISO8601Z)。"""
    dt = datetime.fromtimestamp(float(value) / 1000.0, tz=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S"), dt.isoformat().replace("+00:00", "Z")


def _iso_to_utc(value: Any) -> str:
    """EONET ISO8601Z -> UTC 的 %Y-%m-%d %H:%M:%S；异常返回空串由 _article 兜底。"""
    raw = _text(value)
    if not raw:
        return ""
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError, OverflowError):
        return ""


def _eonet_category(categories: Any) -> str:
    items = [categories] if isinstance(categories, dict) else categories
    if not isinstance(items, (list, tuple)):
        return "灾情"
    for item in items:
        candidates = [_text(item.get("id")), _text(item.get("title"))] if isinstance(item, dict) else [_text(item)]
        for raw in candidates:
            key = re.sub(r"[^a-z0-9]", "", raw.lower())
            if key in EONET_CATEGORY_ZH:
                return EONET_CATEGORY_ZH[key]
    return "灾情"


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

    @staticmethod
    def _json_from_text(text: Optional[str]) -> Tuple[Optional[Any], Optional[str]]:
        try:
            return json.loads((text or "").strip().lstrip("\ufeff")), None
        except (ValueError, TypeError) as exc:
            return None, f"响应不是 JSON: {exc}"

    def _load_json(self, url: str, kind: str) -> Tuple[Optional[Any], Optional[str]]:
        """取结构化 JSON：新源对 content-type 与 BOM 做容错，旧源保持 get_json 行为。"""
        if kind in ("usgs", "eonet", "nmc_alarm"):
            # EONET 的 content-type 是 application/rss+xml，但 body 实际是 JSON；
            # get_content 一次请求给出 payload/text 双视图，再用 json.loads 兜底。
            get_content = getattr(self.fetcher, "get_content", None)
            if callable(get_content):
                try:
                    payload, text, err = get_content(url)
                    if err:
                        return None, err
                    if isinstance(payload, (dict, list)):
                        return payload, None
                    return self._json_from_text(text)
                except Exception as exc:
                    logger.debug("[OfficialSource] get_content 不可用，退回文本解析: %s", exc)
            get_text = getattr(self.fetcher, "get_text", None)
            if callable(get_text):
                try:
                    text, err = get_text(url)
                except Exception as exc:
                    return None, f"HTTP 读取失败 {type(exc).__name__}: {exc}"
                if err:
                    return None, err
                return self._json_from_text(text)
        return self.fetcher.get_json(url)

    def _parse_usgs_geojson(self, payload: Any, source: Dict[str, Any],
                            max_results: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """USGS GeoJSON 地震目录 -> 每条事件一篇中文速报 + 最多 50 条热点信号。"""
        features = payload.get("features") if isinstance(payload, dict) else None
        if not isinstance(features, list):
            return [], []
        topics: List[Dict[str, Any]] = []
        articles: List[Dict[str, Any]] = []
        seen_urls = set()
        name = _text(source.get("name"))
        limit = _limit(max_results)
        for feature in features:
            if len(articles) >= limit:
                break
            try:
                if not isinstance(feature, dict):
                    continue
                props = feature.get("properties")
                if not isinstance(props, dict):
                    continue
                geometry = feature.get("geometry")
                coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
                if not isinstance(coords, (list, tuple)) or len(coords) < 2:
                    continue
                lon, lat = _text(coords[0]), _text(coords[1])
                depth = _text(coords[2]) if len(coords) > 2 else ""
                place = _text(props.get("place")) or "未知地区"
                mag = _text(props.get("mag")) or "未知"
                try:
                    publish_time, iso_time = _epoch_ms_to_utc(props.get("time"))
                except (TypeError, ValueError, OverflowError, OSError):
                    publish_time, iso_time = "", ""
                event_id = _text(feature.get("id") or props.get("code") or props.get("ids"))
                url = _text(props.get("url"))
                fallback = "https://earthquake.usgs.gov/earthquakes/eventpage/%s" % event_id if event_id else ""
                if not url or url in seen_urls:
                    url = fallback
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                # 正文含「地震」「震级」「速报」等本地灾害主题词，保证相关性过滤通过
                content = ("官方速报：%s 发生 M%s 级地震（震级 %s，震源深度 %s km，"
                           "发震时刻 %s，经纬度 %s,%s）") % (
                    place, mag, mag, depth or "未知", iso_time or "未提供", lon, lat)
                keyword = ("地震 %s" % place)[:64]
                articles.append(self._article("官方", content, keyword, name, url, publish_time))
                try:
                    heat = max(10000.0, float(mag) * 10000)
                except (TypeError, ValueError):
                    heat = 10000.0
                if len(topics) < 50:
                    topics.append({
                        "platform": "官方", "keyword": keyword, "heat": heat,
                        "rank": len(topics) + 1, "url": url,
                        "source": "official", "signal": "usgs",
                    })
            except Exception as exc:  # 单条坏数据不中断整批解析
                logger.debug("[OfficialSource] USGS 条目跳过: %s", exc)
                continue
        return topics, articles

    def _parse_eonet_events(self, payload: Any, source: Dict[str, Any],
                            max_results: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """NASA EONET 开放事件 -> 每条事件一篇中文灾情通报 + 最多 50 条热点信号。"""
        events = payload.get("events") if isinstance(payload, dict) else None
        if not isinstance(events, list):
            return [], []
        topics: List[Dict[str, Any]] = []
        articles: List[Dict[str, Any]] = []
        seen_urls = set()
        name = _text(source.get("name"))
        limit = _limit(max_results)
        for event in events:
            if len(articles) >= limit:
                break
            try:
                if not isinstance(event, dict):
                    continue
                event_id = _text(event.get("id"))
                title = _text(event.get("title")) or event_id or "未知事件"
                category = _eonet_category(event.get("categories"))
                geometry = event.get("geometry")
                first = geometry[0] if isinstance(geometry, list) and geometry and isinstance(geometry[0], dict) else {}
                coords = first.get("coordinates")
                lon = _text(coords[0]) if isinstance(coords, (list, tuple)) and len(coords) > 0 else "未知"
                lat = _text(coords[1]) if isinstance(coords, (list, tuple)) and len(coords) > 1 else "未知"
                when = _text(first.get("date")) or "未提供"
                publish_time = _iso_to_utc(first.get("date"))
                sources = event.get("sources")
                source_url = ""
                if isinstance(sources, list) and sources and isinstance(sources[0], dict):
                    source_url = _text(sources[0].get("url"))
                url = _text(event.get("link")) or source_url
                fallback = "https://eonet.gsfc.nasa.gov/api/v3/events/%s" % event_id if event_id else ""
                if not url or url in seen_urls:
                    url = fallback
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                # 中文类别含「山火/暴雨/灾情」等灾害主题词，保证相关性过滤通过
                content = "官方灾情通报：%s（%s，发生时刻 %s，经纬度 %s,%s）" % (
                    title, category, when, lon, lat)
                keyword = ("%s %s" % (category, title))[:64]
                articles.append(self._article("官方", content, keyword, name, url, publish_time))
                if len(topics) < 50:
                    topics.append({
                        "platform": "官方", "keyword": keyword, "heat": 12000.0,
                        "rank": len(topics) + 1, "url": url,
                        "source": "official", "signal": "eonet",
                    })
            except Exception as exc:  # 单条坏数据不中断整批解析
                logger.debug("[OfficialSource] EONET 条目跳过: %s", exc)
                continue
        return topics, articles

    def _parse_nmc_alarms(self, payload: Any, source: Dict[str, Any],
                          max_results: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """中央气象台预警信号 -> 每条预警一篇中文通报 + 最多 50 条热点信号。

        只取接口返回的真实 alertid / issuetime / title / url；标题自带省县地名，
        正文含「预警」保证本地相关性规则通过，不补充或推测任何坐标。
        """
        page = (payload.get("data") or {}).get("page") if isinstance(payload, dict) else None
        rows = page.get("list") if isinstance(page, dict) else None
        if not isinstance(rows, list):
            return [], []
        topics: List[Dict[str, Any]] = []
        articles: List[Dict[str, Any]] = []
        limit = _limit(max_results)
        name = _text(source.get("name"))
        for row in rows:
            if len(articles) >= limit:
                break
            if not isinstance(row, dict):
                continue
            title = _text(row.get("title"))
            issued = _text(row.get("issuetime"))
            alert_id = _text(row.get("alertid"))
            if not title:
                continue
            url = _text(row.get("url"))
            if url.startswith("/"):
                url = "https://www.nmc.cn" + url
            elif not url and alert_id:
                url = "https://www.nmc.cn/publish/alarm/%s.html" % alert_id
            content = "官方气象预警：%s（发布时间 %s 北京时间）" % (title, issued or "未提供")
            keyword = title[:64]
            # 入库时间统一为 UTC 字符串，与 USGS / EONET 速报保持同一口径
            publish_time = ""
            try:
                bjt = datetime.strptime(issued, "%Y/%m/%d %H:%M")
                publish_time = (bjt - timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                pass
            articles.append(self._article("官方", content, keyword, name, url, publish_time))
            if len(topics) < 50:
                topics.append({
                    "platform": "官方", "keyword": keyword, "heat": 12000.0,
                    "rank": len(topics) + 1, "url": url,
                    "source": "official", "signal": "nmc_alarm",
                })
        return topics, articles

    def collect(self, keyword: str = "", max_results: int = 10, bulk: bool = False
                ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
        """返回 (热点信号, 文章, 错误原因)。热点信号可参与阈值监控。

        bulk=True 时才访问标记 bulk 的大体量官方源（USGS/EONET），避免 5 分钟一次
        的热榜探测和每次关键词搜索都去下载大文件。
        """
        topics: List[Dict[str, Any]] = []
        articles: List[Dict[str, Any]] = []
        errors: List[str] = []
        for source in self.sources:
            if not isinstance(source, dict) or not source.get("enabled"):
                continue
            if source.get("bulk") and not bulk:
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
            payload, err = self._load_json(url, kind)
            if err:
                errors.append(f"{name}: {err}")
                continue
            try:
                if kind == "earthquake":
                    new_topics, new_articles = self._parse_earthquake(payload, source, max_results)
                elif kind == "weather":
                    new_topics, new_articles = self._parse_weather(payload, source)
                elif kind == "usgs":
                    new_topics, new_articles = self._parse_usgs_geojson(payload, source, max_results)
                elif kind == "eonet":
                    new_topics, new_articles = self._parse_eonet_events(payload, source, max_results)
                elif kind == "nmc_alarm":
                    new_topics, new_articles = self._parse_nmc_alarms(payload, source, max_results)
                else:
                    new_topics, new_articles = [], []
            except Exception as exc:
                errors.append(f"{name}: 解析失败 {type(exc).__name__}: {exc}")
                continue
            topics.extend(new_topics)
            articles.extend(new_articles)
        return topics[:50], articles[:max_results], errors
