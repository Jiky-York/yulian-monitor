"""
社交平台公开 HTTP 数据源（微博 / 抖音 / 小红书 / 自定义源）。

设计原则：
1. 只请求公开热榜、公开搜索接口与公开 RSS/Atom，不需要本机浏览器与 Cookie；
2. 平台接口可能改版或要求 Cookie，任何失败都返回可读原因，不中断主链路；
3. 端点可通过 CRAWLER_HTTP_SOURCES 覆盖，支持数组、逗号分隔字符串与 rss 端点，
   离线演示可用 CRAWLER_FIXTURE_PATH 样本；
4. 支持多页 / 游标翻页；JSON 解析失败时依次尝试内嵌 JSON、HTML 卡片、RSS/Atom 兜底；
5. 输出统一结构，供 services/crawler_service.py 直接入库。
"""
import html as html_lib
import json
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from crawler.http_client import HttpFetcher
from utils.datetime_utils import now_bjt

logger = logging.getLogger("MonitoringCrawler")

# 各平台公开接口。可被 CRAWLER_HTTP_SOURCES 整体覆盖或按平台覆盖。
# 值可以是字符串、字符串数组或逗号分隔字符串；rss 为公开订阅源，采集时一并尝试。
DEFAULT_ENDPOINTS: Dict[str, Dict[str, Any]] = {
    "微博": {
        "hot": "https://weibo.com/ajax/side/hotSearch",
        "search": "https://m.weibo.cn/api/container/getIndex",
    },
    "抖音": {
        # 完整参数来自公开热榜聚合项目 imsyy/DailyHotApi 的 douyin 路由；缺参数时接口返回空 body
        "hot": "https://www.douyin.com/aweme/v1/web/hot/search/list/?device_platform=webapp&aid=6383&channel=channel_pc_web&detail_list=1",
        "search": "https://www.douyin.com/aweme/v1/web/general/search/single/",
    },
    "小红书": {
        "hot": "https://www.xiaohongshu.com/explore",
        "search": "https://www.xiaohongshu.com/search_result",
    },
}

# 官方热榜要求来源页才放行；做法与 GitHub 上 imsyy/DailyHotApi 的各平台路由一致。
# 仅补齐浏览器正常访问就会带的 Referer，不做签名伪造或登录态复用。
PLATFORM_HEADERS: Dict[str, Dict[str, str]] = {
    "微博": {"Referer": "https://weibo.com/"},
    "抖音": {"Referer": "https://www.douyin.com/"},
    "小红书": {"Referer": "https://www.xiaohongshu.com/"},
}
# 榜单条目没有单条链接时，回退到该平台真实的公开榜单页，供「一键查看原文」
PLATFORM_HOME: Dict[str, str] = {
    "微博": "https://s.weibo.com/top/summary/",
    "抖音": "https://www.douyin.com/hot",
    "小红书": "https://www.xiaohongshu.com/explore",
}

_ENDPOINT_KEYS = ("hot", "search", "rss")
DEFAULT_HOT_LIMIT = 200       # 榜单上限（原 50 条硬截断）
DEFAULT_SEARCH_PAGES = 3      # 采集器 / 搜索函数默认翻页数
MAX_SEARCH_PAGES = 5          # 允许的搜索页上限（5 页）
DEFAULT_SCAN_DEPTH = 12       # 嵌套扫描深度（原 5）
DEFAULT_SCAN_ITEMS = 200      # 单个候选列表遍历条数（原 20 / 50）
EMPTY_PAGE_LIMIT = 2          # 连续空页提前停止

# 榜单/搜索响应里常见的列表字段名
_LIST_KEYS = ("realtime", "word_list", "card_group", "cards", "data", "items",
              "list", "notes", "aweme_list", "hot_list", "topics")

_FEED_TAG_RE = re.compile(r"<\s*(?:[\w.-]+:)?(?:rss|RDF|feed|channel|item|entry)\b", re.I)
_MARKUP_RE = re.compile(r"<\s*(?:!doctype|html|head|body|script|article|section|li|div|a|rss|feed|item|entry|channel|\?xml)\b", re.I)
_SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)
_JSONLD_TYPE_RE = re.compile(r"type\s*=\s*['\"]application/ld\+json['\"]", re.I)
_ASSIGN_RE = re.compile(r"(?:window\.)?__[A-Z_0-9]+__\s*=\s*", re.I)
_CARD_RE = re.compile(r"<(article|section|li|div)\b([^>]*)>(.*?)</\1\s*>", re.S | re.I)
_ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a\s*>", re.S | re.I)
_HREF_RE = re.compile(r"href\s*=\s*['\"]([^'\"]+)['\"]", re.I)
_CARD_CLASS_RE = re.compile(r"(card|item|title|entry|post|note|feed|result|hot|rank|news|article|list|content)", re.I)
_NOISE_BLOCK_RE = re.compile(r"<(script|style|noscript|svg|nav|footer|header|aside)\b[^>]*>.*?</\1\s*>", re.S | re.I)
_NOISE_RE = re.compile(r"^(首页|导航|登录|注册|下载|更多|下一页|上一页|返回|搜索|关于|版权|copyright|javascript|menu|nav)", re.I)
_CDATA_RE = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)
_ITEM_RE = re.compile(r"<((?:[\w.-]+:)?item|(?:[\w.-]+:)?entry)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)


def _record_metric(source: str, url: str, ok: bool, items: int = 0,
                   elapsed_ms: float = 0.0, error: str = "") -> None:
    """埋点契约：只调用 services.metrics_service.record_request，失败绝不影响采集。"""
    try:
        from services.metrics_service import record_request
        record_request(source, url, ok, items=items, elapsed_ms=elapsed_ms, error=error)
    except Exception as exc:
        logger.debug("[HttpSources] 请求埋点跳过: %s", exc)


def _short_url(url: str) -> str:
    return url if len(url) <= 90 else url[:90] + "…"


def _as_urls(value: Any) -> List[str]:
    """端点值 -> URL 列表：字符串、数组、逗号分隔字符串均可。"""
    parts: List[str] = []
    if isinstance(value, str):
        parts = value.split(",")
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            if isinstance(item, str):
                parts.extend(item.split(","))
    else:
        return []
    return [x.strip() for x in parts if x.strip().lower().startswith(("http://", "https://"))]


def _endpoints(platform: str, custom: Optional[Dict[str, Any]] = None) -> Dict[str, List[str]]:
    base: Dict[str, List[str]] = {key: [] for key in _ENDPOINT_KEYS}
    for key, value in DEFAULT_ENDPOINTS.get(platform, {}).items():
        if key in _ENDPOINT_KEYS:
            base[key] = _as_urls(value)
    override = (custom or {}).get(platform)
    if isinstance(override, dict):
        for key in _ENDPOINT_KEYS:
            if key in override:
                base[key] = _as_urls(override[key])  # 显式空值表示禁用该类型端点
    return base


def _platform_names(platform: Optional[str], custom: Optional[Dict[str, Any]] = None) -> List[str]:
    if platform not in (None, "", "all"):
        return [str(platform)]
    names = list(DEFAULT_ENDPOINTS.keys())
    for key, value in (custom or {}).items():
        if isinstance(value, dict) and key not in names:
            names.append(str(key))
    return names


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


def _scan_limits(fetcher: HttpFetcher, scan_depth: Optional[int] = None,
                 scan_items: Optional[int] = None) -> Tuple[int, int]:
    """扫描上限可来自函数参数，也可来自 HttpFetcher 构造参数。"""
    try:
        depth = int(scan_depth if scan_depth is not None
                    else getattr(fetcher, "max_depth", DEFAULT_SCAN_DEPTH))
        items = int(scan_items if scan_items is not None
                    else getattr(fetcher, "max_items", DEFAULT_SCAN_ITEMS))
    except (TypeError, ValueError):
        depth, items = DEFAULT_SCAN_DEPTH, DEFAULT_SCAN_ITEMS
    return max(1, min(depth, 30)), max(1, min(items, 1000))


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


def _find_lists(payload: Any, depth: int = 0, max_depth: int = DEFAULT_SCAN_DEPTH,
                max_items: int = DEFAULT_SCAN_ITEMS) -> List[List[Any]]:
    """在嵌套响应中找到候选列表；深度与遍历条数均可配置，兼容各家接口结构差异。"""
    found: List[List[Any]] = []
    if depth > max_depth:
        return found
    if isinstance(payload, list):
        if payload and all(isinstance(x, dict) for x in payload):
            found.append(payload)
        for item in payload[:max_items]:
            if isinstance(item, (dict, list)):
                found.extend(_find_lists(item, depth + 1, max_depth, max_items))
    elif isinstance(payload, dict):
        for key in _LIST_KEYS:
            value = payload.get(key)
            if isinstance(value, (list, dict)) and value:
                # 列表键下也可能是 {"data": {"cards": [...]}} 这类再包一层的结构
                found.extend(_find_lists(value, depth + 1, max_depth, max_items))
        for key, value in payload.items():
            if key in _LIST_KEYS or not isinstance(value, (dict, list)):
                continue
            found.extend(_find_lists(value, depth + 1, max_depth, max_items))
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
        "url": str(_pick(item, "url", "link", "mobileUrl", default="")) or PLATFORM_HOME.get(platform, ""),
        "time": str(_pick(item, "publish_time", "event_time", "onboard_time", "timestamp", default="")),
        "source": "http",
    }


def fetch_hot_topics(fetcher: HttpFetcher, platform: Optional[str] = None,
                     custom: Optional[Dict[str, Any]] = None,
                     fixture_path: str = "", hot_limit: int = DEFAULT_HOT_LIMIT,
                     scan_depth: Optional[int] = None,
                     scan_items: Optional[int] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """读取热榜，返回 (热点列表, 错误原因列表)。"""
    limit = max(1, int(hot_limit or DEFAULT_HOT_LIMIT))
    fixture = _load_fixture(fixture_path)
    if fixture.get("hot_topics"):
        rows = [dict(x, source="fixture") for x in fixture["hot_topics"] if isinstance(x, dict)]
        return [r for r in rows if not platform or platform == "all" or r.get("platform") == platform][:limit], []

    depth, items = _scan_limits(fetcher, scan_depth, scan_items)
    names = _platform_names(platform, custom)
    topics, errors = _collect_platforms(fetcher, names, custom, "hot", "", limit, 1, depth, items)
    return topics[:limit], errors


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


# ---------------------------------------------------------------------------
# 文本兜底解析：内嵌 JSON / HTML 卡片 / RSS-Atom
# ---------------------------------------------------------------------------

def _clean_text(raw: str) -> str:
    """去脚本/导航块、去标签、去实体、折叠空白，并截断到 5000 字。"""
    text = _CDATA_RE.sub(lambda m: m.group(1), raw or "")
    text = _NOISE_BLOCK_RE.sub(" ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:5000].strip()


def _is_noise(text: str) -> bool:
    """过滤脚本、导航、纯符号等无信息文本。"""
    if len(text) < 4:
        return True
    if _NOISE_RE.search(text):
        return True
    if re.search(r"(function\s*\(|var\s+\w+\s*=|window\.|document\.|@context|CDATA|\{\s*\")", text):
        return True
    if re.fullmatch(r"[\d\s\W_]+", text, re.UNICODE):
        return True
    return False


def _article_row(text: str, url: str = "", publish_time: str = "",
                 author: str = "") -> Dict[str, Any]:
    """构造与 _normalize_article / _normalize_topic 兼容的原始行。"""
    clean = _clean_text(text)
    return {
        "title": clean[:80],
        "content": clean,
        "url": url,
        "publish_time": str(publish_time)[:64],
        "author": {"id": author} if author else {},
    }


def _decode_json_blob(raw: str) -> Optional[Any]:
    """容错解析脚本内嵌 JSON：BOM、JSONP、undefined、尾部分号。"""
    text = (raw or "").strip().lstrip("\ufeff")
    if not text:
        return None
    candidates = (text, re.sub(r"(?<![A-Za-z0-9_$])undefined(?![A-Za-z0-9_$])", "null", text))
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (ValueError, TypeError):
            pass
        starts = [i for i in (candidate.find("{"), candidate.find("[")) if i >= 0]
        if not starts:
            continue
        try:
            value, _ = json.JSONDecoder().raw_decode(candidate[min(starts):])
            return value
        except ValueError:
            continue
    return None


def _script_payloads(text: str) -> List[Any]:
    """提取 __INITIAL_STATE__ / __NUXT__ / __NEXT_DATA__ / JSON-LD 等内嵌 JSON。"""
    payloads: List[Any] = []
    for attrs, body in _SCRIPT_RE.findall(text):
        body = body.strip()
        if not body or len(body) > 2000000:
            continue
        if _JSONLD_TYPE_RE.search(attrs):
            blob = _decode_json_blob(body)
        else:
            match = _ASSIGN_RE.search(body)
            blob = _decode_json_blob(body[match.end():]) if match else None
        if blob is not None:
            payloads.append(blob)
    return payloads


def _local_tag(tag: Any) -> str:
    """ElementTree 标签去命名空间 / 前缀，兼容 Atom 与带前缀 RSS。"""
    if not isinstance(tag, str):
        return ""
    return tag.split("}")[-1].split(":")[-1].lower()


def _feed_article_row(fields: Dict[str, str]) -> Optional[Dict[str, Any]]:
    title = _clean_text(fields.get("title") or "")
    body = _clean_text(fields.get("body") or "")
    text = (title + " — " + body if title and body else (title or body))[:5000].strip()
    if not text or _is_noise(text):
        return None
    return _article_row(text, fields.get("url") or "", fields.get("date") or "",
                        fields.get("author") or "")


def _parse_feed_xml(text: str, limit: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    # 只解析公开订阅源文本：拒绝 DTD/实体声明（防 XXE/实体膨胀），并限制体积，
    # 不满足条件时交给正则解析器兜底，避免把外部内容交给 stdlib XML 解析器。
    if len(text) > 2000000 or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, re.I):
        return rows
    try:
        root = ET.fromstring(text.strip())
    except (ET.ParseError, ValueError) as exc:
        logger.debug("[HttpSources] RSS XML 解析失败，改用正则: %s", exc)
        return rows
    for elem in root.iter():
        if _local_tag(elem.tag) not in ("item", "entry"):
            continue
        fields: Dict[str, str] = {}
        for child in elem:
            key = _local_tag(child.tag)
            value = "".join(child.itertext()).strip()  # CDATA 由 ElementTree 自动还原
            if key == "link":
                fields.setdefault("url", child.get("href") or value)
            elif key in ("encoded", "content", "description", "summary"):
                fields.setdefault("body", value)
            elif key in ("pubdate", "published", "updated", "date"):
                fields.setdefault("date", value)
            elif key in ("author", "name", "creator"):
                fields.setdefault("author", _clean_text(value))
            elif key == "title":
                fields.setdefault("title", value)
            elif key in ("guid", "id"):
                fields.setdefault("url", fields.get("url") or value)
        row = _feed_article_row(fields)
        if row:
            rows.append(row)
        if len(rows) >= limit:
            break
    return rows


def _feed_field(block: str, *names: str) -> str:
    for name in names:
        pattern = r"<(?:[\w.-]+:)?" + re.escape(name) + r"\b[^>]*>(.*?)</(?:[\w.-]+:)?" + re.escape(name) + r"\s*>"
        match = re.search(pattern, block, re.S | re.I)
        if match:
            return _clean_text(match.group(1))
    return ""


def _parse_feed_regex(text: str, limit: int) -> List[Dict[str, Any]]:
    """XML 不规范（未闭合标签、命名空间缺失）时用正则兜底。"""
    rows: List[Dict[str, Any]] = []
    for _, block in _ITEM_RE.findall(text):
        link = re.search(r"<link\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"]", block, re.I)
        fields = {
            "title": _feed_field(block, "title"),
            "body": _feed_field(block, "encoded", "description", "summary", "content"),
            "url": link.group(1) if link else _feed_field(block, "link", "guid", "id"),
            "date": _feed_field(block, "pubDate", "published", "updated", "date"),
            "author": _feed_field(block, "author", "creator", "name"),
        }
        row = _feed_article_row(fields)
        if row:
            rows.append(row)
        if len(rows) >= limit:
            break
    return rows


def _parse_feed_rows(text: str, limit: int) -> List[Dict[str, Any]]:
    rows = _parse_feed_xml(text, limit)
    if not rows:
        rows = _parse_feed_regex(text, limit)
    return _dedupe_rows(rows, limit)


def _extract_card_rows(html_text: str, limit: int) -> List[Dict[str, Any]]:
    """常见卡片标签（article/section/li/标题类 div）与 <a href> + 文本。"""
    rows: List[Dict[str, Any]] = []
    seen = set()

    def add(raw: str, url: str) -> None:
        if len(rows) >= limit:
            return
        clean = _clean_text(raw)
        if not clean or clean in seen or _is_noise(clean):
            return
        seen.add(clean)
        rows.append(_article_row(clean, url))

    for tag, attrs, inner in _CARD_RE.findall(html_text):
        if len(rows) >= limit:
            break
        if tag.lower() == "div" and not _CARD_CLASS_RE.search(attrs):
            continue
        href = _HREF_RE.search(inner)
        add(inner, href.group(1) if href else "")
    if len(rows) < limit:
        for attrs, inner in _ANCHOR_RE.findall(html_text):
            if len(rows) >= limit:
                break
            href = _HREF_RE.search(attrs)
            url = href.group(1) if href else ""
            if url.startswith(("javascript:", "#")):
                continue
            add(inner, url)
    return rows


def _looks_like_article(row: Dict[str, Any]) -> bool:
    return any(key in row for key in ("headline", "title", "content", "description", "text", "desc", "word"))


def _dedupe_rows(rows: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = str(_pick(row, "content", "title", "headline", "word", "desc", default="")) or str(id(row))
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
        if len(out) >= limit:
            break
    return out


def _items_from_json(payload: Any, max_depth: int, max_items: int,
                     limit: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if limit <= 0:
        return rows
    if isinstance(payload, dict) and _looks_like_article(payload):
        rows.append(payload)  # JSON-LD 单条新闻对象等
    for found in _find_lists(payload, max_depth=max_depth, max_items=max_items):
        for item in found[:max_items]:
            if isinstance(item, dict):
                rows.append(item)
            if len(rows) >= limit:
                break
        if len(rows) >= limit:
            break
    return _dedupe_rows(rows, limit)


def _parse_text_rows(text: str, max_depth: int, max_items: int,
                     limit: int) -> Tuple[List[Dict[str, Any]], str]:
    """JSON 失败后的文本兜底：RSS/Atom -> 内嵌 JSON -> HTML 卡片，返回 (原始行, 失败原因)。"""
    rows: List[Dict[str, Any]] = []
    if limit <= 0:
        return rows, ""
    if _FEED_TAG_RE.search(text[:8000]):
        rows.extend(_parse_feed_rows(text, limit))
    if len(rows) < limit:
        for blob in _script_payloads(text):
            rows.extend(_items_from_json(blob, max_depth, max_items, limit - len(rows)))
            if len(rows) >= limit:
                break
    if len(rows) < limit:
        rows.extend(_extract_card_rows(text, limit - len(rows)))
    rows = _dedupe_rows(rows, limit)
    reason = "" if rows else (
        "文本响应未识别到内嵌 JSON / 卡片链接 / RSS-Atom 条目（前 80 字符: %r）" % text[:80]
    )
    return rows, reason


def _collect_rows(payload: Any, text: str, max_depth: int, max_items: int,
                  limit: int) -> Tuple[List[Dict[str, Any]], str]:
    rows, reason = [], ""
    if payload is not None:
        rows = _items_from_json(payload, max_depth, max_items, limit)
    if text and len(rows) < limit and _MARKUP_RE.search(text[:4000]):
        text_rows, text_reason = _parse_text_rows(text, max_depth, max_items, limit - len(rows))
        rows.extend(text_rows)
        if not rows and text_reason:
            reason = text_reason
    rows = _dedupe_rows(rows, limit)
    if not rows and not reason:
        reason = "响应无可解析条目（已尝试 JSON 列表、内嵌 JSON、卡片与 RSS/Atom）"
    return rows, "" if rows else reason


# ---------------------------------------------------------------------------
# 请求、分页游标与多端点候选
# ---------------------------------------------------------------------------

def _fetch_content(fetcher: HttpFetcher, url: str, params: Dict[str, Any],
                   source: str, headers: Optional[Dict[str, str]] = None
                   ) -> Tuple[Optional[Any], str, Optional[str], float]:
    """返回 (payload, text, error, elapsed_ms)；兼容只有 get_json/get_text 的旧客户端。"""
    started = time.time()
    payload: Optional[Any] = None
    text = ""
    err: Optional[str] = None
    try:
        if hasattr(fetcher, "get_content"):
            payload, raw, err = fetcher.get_content(url, params=params, headers=headers)
            text = raw or ""
        else:
            payload, err = fetcher.get_json(url, params=params, headers=headers)
            if err:
                raw, text_err = fetcher.get_text(url, params=params, headers=headers)
                if not text_err:
                    text, err = raw or "", None
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
    elapsed = (time.time() - started) * 1000.0
    if err:
        _record_metric(source, url, False, 0, elapsed, str(err))
        return None, "", str(err), elapsed
    return payload, text, None, elapsed


_CURSOR_KEYS = ("next_cursor", "nextCursor", "next_offset", "max_id_str", "max_id",
                "since_id", "cursor", "next")


def _next_cursor(payload: Any) -> Tuple[str, bool]:
    """从响应中提取下一页游标；同时识别 has_more=false 之类的结束标记。"""
    state = {"cursor": "", "has_more": True}

    def walk(node: Any, depth: int) -> None:
        if depth > 6:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                lower = str(key).lower()
                if lower in ("has_more", "hasmore", "has_next", "hasnext") and value in (False, 0, "0", "false", None):
                    state["has_more"] = False
                if not state["cursor"] and key in _CURSOR_KEYS and isinstance(value, (str, int, float)):
                    if str(value) not in ("", "0", "0.0", "None", "null"):
                        state["cursor"] = str(value)
                if isinstance(value, (dict, list)):
                    walk(value, depth + 1)
        elif isinstance(node, list):
            for value in node[:20]:
                walk(value, depth + 1)

    walk(payload, 0)
    return state["cursor"], state["has_more"]


def _render_endpoint(template: str, base_params: Dict[str, Any], page_index: int,
                     cursor: str, page_size: int, keyword: str = "",
                     single_page: bool = False) -> Tuple[str, Dict[str, Any], str]:
    """按端点特征选择 {page}/{offset}/{cursor} 模板或 query 参数，返回 (url, params, 模式)。"""
    url = template.replace("{keyword}", quote(keyword or ""))
    params = dict(base_params)
    if single_page:
        # 热榜 / RSS 只请求一次，不追加分页参数，保持原接口语义
        url = url.replace("{page}", "1").replace("{offset}", "0").replace("{cursor}", "")
        return url, params, "page"
    page_no = page_index + 1
    offset = page_index * page_size
    cur = cursor or ""
    # 模板优先：模板已带分页占位符时不再追加同名 query 参数，避免出现重复参数
    if "{cursor}" in url:
        mode = "cursor"
        url = url.replace("{cursor}", quote(cur))
    elif "{offset}" in url:
        mode = "offset"
        url = url.replace("{offset}", str(offset))
    elif "{page}" in url:
        mode = "page"
        url = url.replace("{page}", str(page_no))
    elif re.search(r"cursor|max_id|since_id", url, re.I):
        mode = "cursor"
        key = "max_id" if "max_id" in url else ("since_id" if "since_id" in url else "cursor")
        params[key] = cur
    elif re.search(r"offset|start=", url, re.I):
        mode = "offset"
        params["offset"] = offset
    else:
        mode = "page"
        params["page"] = page_no
    return url, params, mode


def _collect_platforms(fetcher: HttpFetcher, names: List[str], custom: Optional[Dict[str, Any]],
                       mode: str, keyword: str, target: int, pages: int,
                       max_depth: int, max_items: int) -> Tuple[List[Dict[str, Any]], List[str]]:
    """统一的多端点 + 分页采集：逐端点、逐页记录错误，条目累计到 target 为止。"""
    out: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen = set()
    row_cap = max(50, min(max_items, 400))
    page_size = max(1, min(target if mode == "search" else 20, 50))
    keys = ("hot", "rss") if mode == "hot" else ("search", "rss")

    for name in names:
        if len(out) >= target:
            break
        ep = _endpoints(name, custom)
        candidates: List[Tuple[str, bool]] = []
        for key in keys:
            for url in ep.get(key, []):
                candidates.append((url, key == "rss"))
        if not candidates:
            errors.append("%s: 未配置%s/RSS 接口" % (name, "热榜" if mode == "hot" else "搜索"))
            continue
        got = 0
        for template, is_rss in candidates:
            if len(out) >= target:
                break
            source = "rss:%s" % name if is_rss else name
            base_params: Dict[str, Any] = {}
            if mode == "search":
                base_params = {"keyword": keyword, "q": keyword, "query": keyword}
                if "m.weibo.cn" in template:
                    base_params["containerid"] = "100103type=1&q=%s" % keyword
            page_cap = 1 if (mode == "hot" or is_rss) else max(1, int(pages or 1))
            cursor = ""
            empty_pages = 0
            for page_index in range(page_cap):
                if len(out) >= target:
                    break
                if page_index:
                    fetcher.pause()  # 页间限流
                url, params, page_mode = _render_endpoint(template, base_params, page_index,
                                                          cursor, page_size, keyword,
                                                          single_page=(page_cap == 1))
                label = "%s[%s]" % (source, _short_url(url))
                payload, text, err, elapsed = _fetch_content(fetcher, url, params, source,
                                                             PLATFORM_HEADERS.get(name))
                if err:
                    errors.append("%s 第%d页: %s" % (label, page_index + 1, err))
                    empty_pages += 1
                    if empty_pages >= EMPTY_PAGE_LIMIT:
                        break
                    continue
                rows, reason = _collect_rows(payload, text, max_depth, max_items, row_cap)
                added = 0
                for row in rows:
                    if len(out) >= target:
                        break
                    item = (_normalize_topic(row, name, len(out) + 1) if mode == "hot"
                            else _normalize_article(row, name, keyword))
                    if not item:
                        continue
                    dedup_key = (item["keyword"] if mode == "hot"
                                 else (name, item["content"][:160]))
                    if dedup_key in seen:
                        continue
                    seen.add(dedup_key)
                    out.append(item)
                    added += 1
                _record_metric(source, url, bool(rows), len(rows), elapsed, "" if rows else reason)
                if not rows:
                    errors.append("%s 第%d页: %s" % (label, page_index + 1, reason))
                got += added
                empty_pages = 0 if added else empty_pages + 1
                if empty_pages >= EMPTY_PAGE_LIMIT:
                    break
                if page_mode == "cursor":
                    next_cursor, has_more = _next_cursor(payload)
                    if not has_more or not next_cursor or next_cursor == cursor:
                        break
                    cursor = next_cursor
        if not got:
            errors.append("%s: %d 个候选端点均未产出有效条目" % (name, len(candidates)))
    return out[:target], errors


def fetch_search_results(fetcher: HttpFetcher, keyword: str, platform: str = "all",
                         max_results: int = 10, custom: Optional[Dict[str, Any]] = None,
                         fixture_path: str = "", pages: int = DEFAULT_SEARCH_PAGES,
                         scan_depth: Optional[int] = None,
                         scan_items: Optional[int] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """关键词搜索，返回 (文章列表, 错误原因列表)。"""
    max_results = max(1, min(int(max_results or 10), 200))
    page_cap = max(1, min(int(pages or DEFAULT_SEARCH_PAGES), MAX_SEARCH_PAGES))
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

    depth, items = _scan_limits(fetcher, scan_depth, scan_items)
    names = _platform_names(platform, custom)
    results, errors = _collect_platforms(fetcher, names, custom, "search", keyword,
                                         max_results, page_cap, depth, items)
    return results[:max_results], errors
