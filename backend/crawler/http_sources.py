"""
社交平台公开 HTTP 数据源（微博 / 抖音 / 小红书）。

设计原则：
1. 只请求公开热榜与公开搜索接口，不需要本机浏览器；
2. 平台接口可能改版或要求 Cookie，任何失败都返回可读原因，不中断主链路；
3. 端点可通过 CRAWLER_HTTP_SOURCES 覆盖，离线演示可用 CRAWLER_FIXTURE_PATH 样本；
4. 输出统一结构，供 services/crawler_service.py 直接入库。
"""
import json
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from crawler.http_client import HttpFetcher
from utils.datetime_utils import now_bjt

logger = logging.getLogger("MonitoringCrawler")

# 各平台公开接口。可被 CRAWLER_HTTP_SOURCES 整体覆盖或按平台覆盖。
DEFAULT_ENDPOINTS: Dict[str, Dict[str, str]] = {
    "微博": {
        "hot": "https://weibo.com/ajax/side/hotSearch",
        "search": "https://m.weibo.cn/api/container/getIndex",
    },
    "抖音": {
        "hot": "https://www.douyin.com/aweme/v1/web/hot/search/list/",
        "search": "https://www.douyin.com/aweme/v1/web/general/search/single/",
    },
    "小红书": {
        "hot": "https://www.xiaohongshu.com/explore",
        "search": "https://www.xiaohongshu.com/search_result",
    },
}

# 榜单/搜索响应里常见的列表字段名
_LIST_KEYS = ("realtime", "word_list", "card_group", "cards", "data", "items",
              "list", "notes", "aweme_list", "hot_list", "topics")


def _endpoints(platform: str, custom: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    base = dict(DEFAULT_ENDPOINTS.get(platform, {}))
    override = (custom or {}).get(platform)
    if isinstance(override, dict):
        base.update({k: v for k, v in override.items() if isinstance(v, str) and v})
    return base


def _load_fixture(path: str) -> Dict[str, Any]:
    if not path:
        return {}
    full = path if os.path.isabs(path) else os.path.join(os.path.dirname(__file__), "..", path)
    try:
        with open(full, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError) as exc:
        logger.warning("[HttpSources] 样本文件读取失败: %s (%s)", path, exc)
        return {}


def _as_number(value: Any) -> float:
    """把 '123万' / '1,234' / 12.5 等统一成数字。"""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    try:
        if text.endswith("万"):
            return float(text[:-1]) * 10000
        if text.endswith("亿"):
            return float(text[:-1]) * 100000000
        return float(text)
    except ValueError:
        return 0.0


def _find_lists(payload: Any, depth: int = 0) -> List[List[Any]]:
    """在嵌套响应中找到候选列表，兼容各家接口结构差异。"""
    found: List[List[Any]] = []
    if depth > 5:
        return found
    if isinstance(payload, list):
        if payload and all(isinstance(x, dict) for x in payload):
            found.append(payload)
        for item in payload[:20]:
            found.extend(_find_lists(item, depth + 1))
    elif isinstance(payload, dict):
        for key in _LIST_KEYS:
            value = payload.get(key)
            if isinstance(value, list) and value:
                found.extend(_find_lists(value, depth + 1))
        for key, value in payload.items():
            if key in _LIST_KEYS or not isinstance(value, (dict, list)):
                continue
            found.extend(_find_lists(value, depth + 1))
    return found


def _pick(item: Dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, "", [], {}):
            return value
    return default


def _normalize_topic(item: Dict[str, Any], platform: str, rank: int) -> Optional[Dict[str, Any]]:
    """榜单条目 -> 统一热点结构（heat 即平台流量指数）。"""
    word = _pick(item, "word", "keyword", "title", "desc", "name", "query", "hot_word", default="")
    word = str(word).strip()
    if not word or len(word) > 80:
        return None
    heat = _as_number(_pick(item, "hot_value", "num", "heat", "hot", "hotScore", "trend", "read_count", default=0))
    # 没有热度值时用榜单排名换算一个保守的流量指数
    if heat <= 0:
        heat = max(0.0, 5000.0 - rank * 100.0)
    return {
        "platform": platform,
        "keyword": word,
        "heat": heat,
        "rank": int(_as_number(_pick(item, "position", "rank", "index", default=rank)) or rank),
        "url": str(_pick(item, "url", "link", default="")),
        "source": "http",
    }


def fetch_hot_topics(fetcher: HttpFetcher, platform: Optional[str] = None,
                     custom: Optional[Dict[str, Any]] = None,
                     fixture_path: str = "") -> Tuple[List[Dict[str, Any]], List[str]]:
    """读取热榜，返回 (热点列表, 错误原因列表)。"""
    fixture = _load_fixture(fixture_path)
    if fixture.get("hot_topics"):
        rows = [dict(x, source="fixture") for x in fixture["hot_topics"] if isinstance(x, dict)]
        return [r for r in rows if not platform or platform == "all" or r.get("platform") == platform], []

    platforms = list(DEFAULT_ENDPOINTS.keys()) if platform in (None, "", "all") else [platform]
    topics: List[Dict[str, Any]] = []
    errors: List[str] = []
    for name in platforms:
        url = _endpoints(name, custom).get("hot")
        if not url:
            errors.append(f"{name}: 未配置热榜接口")
            continue
        payload, err = fetcher.get_json(url)
        if err:
            errors.append(f"{name}: {err}")
            continue
        lists = _find_lists(payload)
        seen = set()
        for rows in lists:
            for item in rows[:50]:
                topic = _normalize_topic(item, name, len(topics) + 1)
                if topic and topic["keyword"] not in seen:
                    seen.add(topic["keyword"])
                    topics.append(topic)
            if len(topics) >= 50:
                break
        if not topics:
            errors.append(f"{name}: 热榜响应无可解析条目")
    return topics[:50], errors


def _normalize_article(item: Dict[str, Any], platform: str, keyword: str) -> Optional[Dict[str, Any]]:
    """搜索结果 -> 统一文章结构（字段与 crawler_service._save_results_sync 对齐）。"""
    # 微博 mblog / 抖音 aweme_info / 小红书 note_card 等多层结构
    for key in ("mblog", "aweme_info", "note_card", "note", "aweme", "status"):
        nested = item.get(key)
        if isinstance(nested, dict):
            item = {**item, **nested}
            break
    author = item.get("user") or item.get("author") or {}
    if not isinstance(author, dict):
        author = {}
    stats = item.get("statistics") or item.get("stats") or item.get("interact_info") or {}
    if not isinstance(stats, dict):
        stats = {}
    text = str(_pick(item, "text", "content", "desc", "title", "text_raw", "description", default="")).strip()
    if not text:
        return None
    # 平台返回的富文本标签
    import re
    text = re.sub(r"<[^>]+>", "", text)
    url = str(_pick(item, "source_url", "url", "scheme", "share_url", default=""))
    created = _pick(item, "created_at", "publish_time", "create_time", "time", default="")
    if isinstance(created, (int, float)) and created > 1e9:
        try:
            created = datetime.fromtimestamp(created).strftime("%Y-%m-%d %H:%M")
        except (ValueError, OSError, OverflowError):
            created = str(created)
    return {
        "platform": platform,
        "content": text,
        "keyword": keyword,
        "publish_time": str(created)[:64],
        "ip_address": str(_pick(item, "ip_address", "region_name", "ip_label", default="未知"))[:64],
        "likes": int(_as_number(_pick(stats, "digg_count", "like_count", "liked_count", "attitudes_count", default=item.get("likes", 0)))),
        "comments": int(_as_number(_pick(stats, "comment_count", "comments_count", default=item.get("comments", 0)))),
        "shares": int(_as_number(_pick(stats, "share_count", "collected_count", "reposts_count", default=item.get("shares", 0)))),
        "user_id": str(_pick(author, "id", "uid", "user_id", default=""))[:128],
        "source_url": url,
        "crawl_time": now_bjt().strftime("%Y-%m-%d %H:%M:%S"),
    }


def fetch_search_results(fetcher: HttpFetcher, keyword: str, platform: str = "all",
                         max_results: int = 10, custom: Optional[Dict[str, Any]] = None,
                         fixture_path: str = "") -> Tuple[List[Dict[str, Any]], List[str]]:
    """关键词搜索，返回 (文章列表, 错误原因列表)。"""
    max_results = max(1, min(int(max_results or 10), 200))
    fixture = _load_fixture(fixture_path)
    if fixture.get("articles"):
        rows = []
        for item in fixture["articles"]:
            if not isinstance(item, dict):
                continue
            if platform not in ("", "all") and item.get("platform") not in (platform, "官方", "微信"):
                continue
            row = dict(item)
            row.setdefault("keyword", keyword)
            row.setdefault("crawl_time", now_bjt().strftime("%Y-%m-%d %H:%M:%S"))
            rows.append(row)
        return rows[:max_results], []

    platforms = list(DEFAULT_ENDPOINTS.keys()) if platform in (None, "", "all") else [platform]
    results: List[Dict[str, Any]] = []
    errors: List[str] = []
    for name in platforms:
        if len(results) >= max_results:
            break
        ep = _endpoints(name, custom)
        url = ep.get("search")
        if not url:
            errors.append(f"{name}: 未配置搜索接口")
            continue
        params: Dict[str, Any] = {"keyword": keyword, "q": keyword, "query": keyword}
        if "m.weibo.cn" in url:
            params["containerid"] = f"100103type=1&q={keyword}"
        payload, err = fetcher.get_json(url, params=params)
        if err:
            errors.append(f"{name}: {err}")
            continue
        count = 0
        for rows in _find_lists(payload):
            for item in rows[:max_results]:
                article = _normalize_article(item, name, keyword)
                if article:
                    results.append(article)
                    count += 1
                if len(results) >= max_results:
                    break
            if len(results) >= max_results:
                break
        if not count:
            errors.append(f"{name}: 搜索响应无可解析条目")
    return results[:max_results], errors
