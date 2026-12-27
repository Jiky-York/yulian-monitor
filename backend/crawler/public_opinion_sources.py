"""
公开「舆情 / 新闻」数据源适配（真实数据，可插拔）。

系统原先偏重灾害类结构化源，这里补充通用舆情与新闻源，均为无需 Cookie / 授权、
可直接 HTTP 访问的公开接口：
- Hacker News Algolia API：单次可取 1000 条真实故事（含 points / num_comments）；
- GDELT DOC 2.0 ArtList：全球新闻文章列表，接口限制 5 秒一次请求，限流时降级；
- 新浪新闻要闻 RSS：中文新闻标题与链接。

约定：
- 只读取真实响应，不生成演示 / 合成数据；
- 文章结构与 official_sources.OfficialSourceClient._article() 完全一致；
- 逐源、逐条 try/except，任何失败都转成中文可读原因返回，绝不抛异常；
- fetcher 的 pause() / close() 由调用方负责（HttpFetcher._request 内部已有礼貌间隔）。
"""
import html
import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from utils.datetime_utils import now_bjt

logger = logging.getLogger("MonitoringCrawler")

DEFAULT_PUBLIC_OPINION_SOURCES: List[Dict[str, Any]] = [
    {"name": "Hacker News 技术舆情", "type": "algolia",
     "url": "https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=1000",
     "enabled": True, "bulk": True},
    {"name": "GDELT 全球新闻舆情", "type": "gdelt",
     "url": ("https://api.gdeltproject.org/api/v2/doc/doc?query=sourcelang%3Aenglish"
             "&mode=artlist&maxrecords=250&format=json&timespan=1d"),
     "enabled": True, "bulk": True},
    {"name": "新浪新闻要闻 RSS", "type": "rss",
     "url": "https://rss.sina.com.cn/news/marquee/ddt.xml",
     "enabled": True, "bulk": True},
]

_MARKUP_RE = re.compile(r"<[^>]+>")
_CDATA_RE = re.compile(r"<!\[CDATA\[|\]\]>", re.I)
_WS_RE = re.compile(r"\s+")
_UNSAFE_XML_RE = re.compile(r"<!\s*(DOCTYPE|ENTITY)\b", re.I)
_ITEM_RE = re.compile(
    r"<(?:[\w.-]+:)?(?:item|entry)\b[^>]*>(.*?)</(?:[\w.-]+:)?(?:item|entry)\s*>",
    re.S | re.I,
)
_HREF_RE = re.compile(r"<link\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"]", re.I)
_MAX_XML_BYTES = 2000000
_STRPTIME_FORMATS = (
    "%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d%H%M%S",
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
)


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _limit(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _clean_text(value: Any) -> str:
    """去标签 / CDATA / HTML 实体，折叠空白（RSS 与标题共用）。"""
    raw = html.unescape(_CDATA_RE.sub("", _text(value)))
    return _WS_RE.sub(" ", _MARKUP_RE.sub(" ", raw)).strip()


def _now_str() -> str:
    return now_bjt().strftime("%Y-%m-%d %H:%M:%S")


def _publish_time(value: Any) -> str:
    """created_at / seendate / pubDate -> 北京时间的 %Y-%m-%d %H:%M:%S。

    无法解析时返回当前北京时间；输出始终为 datetime.fromisoformat 可解析的朴素格式。
    """
    raw = _text(value)
    if not raw:
        return _now_str()
    dt: Optional[datetime] = None
    try:  # ISO8601（含 Z 与时区偏移）
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, TypeError, OverflowError):
        dt = None
    if dt is None:  # GDELT seendate 等紧凑格式
        for fmt in _STRPTIME_FORMATS:
            try:
                dt = datetime.strptime(raw, fmt)
                break
            except (ValueError, TypeError, OverflowError):
                continue
    if dt is None:  # RFC 2822 / RSS pubDate
        try:
            dt = parsedate_to_datetime(raw)
        except (TypeError, ValueError, IndexError, OverflowError):
            dt = None
    if dt is None:
        return _now_str()
    try:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)  # 源侧 Z / 紧凑时间均为 UTC
        return dt.astimezone(now_bjt().tzinfo).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError, OverflowError, OSError):
        return _now_str()


def _article(content: str, keyword: str, publish_time: str, likes: int, comments: int,
             source_url: str, source_name: str) -> Dict[str, Any]:
    """字段与 OfficialSourceClient._article() 完全一致（platform 统一为「舆情」）。"""
    return {
        "platform": "舆情",
        "content": content[:5000],
        "keyword": keyword[:64],
        "publish_time": (publish_time or _now_str())[:64],
        "ip_address": "公开来源",
        "likes": likes,
        "comments": comments,
        "shares": 0,
        "user_id": "",  # 合规：不采集个人标识
        "source_url": source_url,
        "crawl_time": _now_str(),
        "source_name": source_name,
    }


def _make_article(title: Any, name: str, likes: int, comments: int,
                  when: Any, source_url: str) -> Optional[Dict[str, Any]]:
    """中文包裹真实标题，保证正文含「舆情」「热点」，keyword 命中舆情主题。"""
    clean_title = _clean_text(title)
    if not clean_title or not source_url:
        return None
    content = "舆情热点：%s（来源 %s，关注 %d，讨论 %d 条）" % (
        clean_title, name, likes, comments)
    return _article(content, "舆情 %s" % clean_title, _publish_time(when),
                    likes, comments, source_url, name)


def _unique_url(candidates: List[str], seen: Set[str]) -> str:
    """优先使用真实链接；重复时用 objectID 链接兜底，仍重复则丢弃该条。"""
    for candidate in candidates:
        url = _clean_text(candidate)
        if url and url not in seen:
            seen.add(url)
            return url
    return ""


def _readable_error(err: Optional[str], sample: str = "") -> str:
    """把限流 / 非 JSON 响应转成中文可读原因。"""
    reason = _text(err)
    detail = _WS_RE.sub(" ", sample or reason)[:160]
    low = detail.lower()
    if "limit requests" in low or "5 seconds" in low or "rate limit" in low:
        return "接口限流（该源限制 5 秒一次请求），本次未返回 JSON：%s" % detail
    if "http 429" in low or "too many requests" in low:
        return "接口限流（该源限制 5 秒一次请求），本次请求被拒绝：%s" % detail
    if reason:
        if "不是 json" in reason.lower() or "不是可用 json" in reason.lower():
            return "响应不是可用 JSON：%s" % detail
        return reason
    return "响应不是可用 JSON：%s" % (detail or "空响应")


def _fetch_json(fetcher: Any, url: str) -> Tuple[Optional[Any], Optional[str]]:
    """取结构化 JSON；限流文本 / BOM / 非标准 content-type 都做容错。"""
    get_content = getattr(fetcher, "get_content", None)
    if callable(get_content):
        try:
            payload, text, err = get_content(url)
        except Exception as exc:
            return None, "HTTP 读取失败 %s: %s" % (type(exc).__name__, exc)
        if err:
            return None, _readable_error(err)
        if isinstance(payload, (dict, list)):
            return payload, None
        stripped = (text or "").strip().lstrip("\ufeff")
        if stripped:
            try:
                loaded = json.loads(stripped)
            except (ValueError, TypeError):
                loaded = None
            if isinstance(loaded, (dict, list)):
                return loaded, None
        return None, _readable_error(None, stripped)
    try:
        payload, err = fetcher.get_json(url)
    except Exception as exc:
        return None, "HTTP 读取失败 %s: %s" % (type(exc).__name__, exc)
    if err:
        return None, _readable_error(err)
    return payload, None


def _fetch_text(fetcher: Any, url: str) -> Tuple[str, Optional[str]]:
    get_text = getattr(fetcher, "get_text", None)
    if callable(get_text):
        try:
            text, err = get_text(url)
            return text or "", err
        except Exception as exc:
            return "", "HTTP 读取失败 %s: %s" % (type(exc).__name__, exc)
    get_content = getattr(fetcher, "get_content", None)
    if callable(get_content):
        try:
            _, text, err = get_content(url)
            return text or "", err
        except Exception as exc:
            return "", "HTTP 读取失败 %s: %s" % (type(exc).__name__, exc)
    return "", "fetcher 不支持 get_text / get_content"


def _local_tag(tag: Any) -> str:
    """ElementTree 标签去命名空间 / 前缀，兼容 Atom 与带前缀 RSS。"""
    if not isinstance(tag, str):
        return ""
    return tag.split("}")[-1].split(":")[-1].lower()


def _rss_field(block: str, *names: str) -> str:
    for name in names:
        match = re.search(
            r"<(?:[\w.-]+:)?" + re.escape(name) + r"\b[^>]*>(.*?)</(?:[\w.-]+:)?"
            + re.escape(name) + r"\s*>", block, re.S | re.I)
        if match:
            return match.group(1)
    return ""


def _parse_rss_regex(text: str) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    for match in _ITEM_RE.finditer(text):
        block = match.group(1)
        href = _HREF_RE.search(block)
        items.append({
            "title": _rss_field(block, "title"),
            "url": href.group(1) if href else _rss_field(block, "link"),
            "date": _rss_field(block, "pubDate", "published", "updated", "date"),
            "guid": _rss_field(block, "guid", "id"),
        })
    return items


def _parse_rss_items(text: str) -> List[Dict[str, str]]:
    """安全解析 RSS：拒绝 DOCTYPE/ENTITY（防 XXE / 实体膨胀），CDATA 由 ET 还原。"""
    if not text:
        return []
    if len(text) > _MAX_XML_BYTES or _UNSAFE_XML_RE.search(text):
        return _parse_rss_regex(text)
    try:
        root = ET.fromstring(text.strip().lstrip("\ufeff"))
    except (ET.ParseError, ValueError) as exc:
        logger.debug("[PublicOpinion] RSS XML 解析失败，改用正则: %s", exc)
        return _parse_rss_regex(text)
    items: List[Dict[str, str]] = []
    for elem in root.iter():
        if _local_tag(elem.tag) not in ("item", "entry"):
            continue
        fields: Dict[str, str] = {}
        for child in elem:
            key = _local_tag(child.tag)
            value = "".join(child.itertext()).strip()
            if key == "title":
                fields.setdefault("title", value)
            elif key == "link":
                fields.setdefault("url", child.get("href") or value)
            elif key in ("pubdate", "published", "updated", "date"):
                fields.setdefault("date", value)
            elif key in ("guid", "id"):
                fields.setdefault("guid", value)
        items.append(fields)
    return items or _parse_rss_regex(text)


def _parse_algolia(payload: Any, name: str, limit: int,
                   seen: Set[str]) -> Tuple[List[Dict[str, Any]], str]:
    hits = payload.get("hits") if isinstance(payload, dict) else (
        payload if isinstance(payload, list) else None)
    if not isinstance(hits, list):
        return [], "响应不是预期的 Algolia JSON 结构（缺少 hits 列表）"
    articles: List[Dict[str, Any]] = []
    for hit in hits:
        if len(articles) >= limit:
            break
        try:
            if not isinstance(hit, dict):
                continue
            title = hit.get("title") or hit.get("story_title")
            object_id = _text(hit.get("objectID") or hit.get("story_id"))
            fallback = "https://news.ycombinator.com/item?id=%s" % object_id if object_id else ""
            url = _unique_url([hit.get("url"), fallback], seen)
            if not url:
                continue
            likes = _limit(hit.get("points"))
            comments = _limit(hit.get("num_comments"))
            row = _make_article(title, name, likes, comments, hit.get("created_at"), url)
            if row:
                articles.append(row)
        except Exception as exc:  # 单条坏数据不中断整批解析
            logger.debug("[PublicOpinion] Algolia 条目跳过: %s", exc)
            continue
    return articles, ""


def _parse_gdelt(payload: Any, name: str, limit: int,
                 seen: Set[str]) -> Tuple[List[Dict[str, Any]], str]:
    rows = payload.get("articles") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return [], "响应不是预期的 GDELT JSON 结构（缺少 articles 列表）"
    articles: List[Dict[str, Any]] = []
    for row in rows:
        if len(articles) >= limit:
            break
        try:
            if not isinstance(row, dict):
                continue
            url = _unique_url([row.get("url")], seen)
            if not url:
                continue
            item = _make_article(row.get("title"), name, 0, 0, row.get("seendate"), url)
            if item:
                articles.append(item)
        except Exception as exc:  # 单条坏数据不中断整批解析
            logger.debug("[PublicOpinion] GDELT 条目跳过: %s", exc)
            continue
    return articles, ""


def _parse_rss(text: str, name: str, limit: int,
               seen: Set[str]) -> Tuple[List[Dict[str, Any]], str]:
    articles: List[Dict[str, Any]] = []
    for fields in _parse_rss_items(text):
        if len(articles) >= limit:
            break
        try:
            if not isinstance(fields, dict):
                continue
            url = _unique_url([fields.get("url"), fields.get("guid")], seen)
            if not url:
                continue
            item = _make_article(fields.get("title"), name, 0, 0, fields.get("date"), url)
            if item:
                articles.append(item)
        except Exception as exc:  # 单条坏数据不中断整批解析
            logger.debug("[PublicOpinion] RSS 条目跳过: %s", exc)
            continue
    return articles, ""


def collect_public_opinion(fetcher: Any,
                           sources: Optional[List[Dict[str, Any]]] = None,
                           max_results: int = 1200) -> Tuple[List[Dict[str, Any]], List[str]]:
    """采集公开舆情 / 新闻源，返回 (统一结构文章列表, 中文可读错误原因)。

    sources=None 使用 DEFAULT_PUBLIC_OPINION_SOURCES；enabled 为假则跳过；
    每个源独立 try/except，限流或解析失败只记入 errors，不影响其它源。
    """
    cap = _limit(max_results)
    config = DEFAULT_PUBLIC_OPINION_SOURCES if sources is None else sources
    articles: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen: Set[str] = set()
    if not isinstance(config, (list, tuple)):
        errors.append("数据源配置格式错误：应为列表")
        return articles[:cap], errors
    for source in config:
        if not isinstance(source, dict) or not source.get("enabled"):
            continue
        name = _text(source.get("name")) or _text(source.get("type")) or "未命名数据源"
        kind = _text(source.get("type")).lower()
        url = _text(source.get("url"))
        try:
            if not url:
                errors.append("%s: 未配置 url" % name)
                continue
            remaining = max(0, cap - len(articles))
            if kind == "algolia":
                payload, err = _fetch_json(fetcher, url)
                if err:
                    errors.append("%s: %s" % (name, err))
                    continue
                rows, reason = _parse_algolia(payload, name, remaining, seen)
            elif kind == "gdelt":
                payload, err = _fetch_json(fetcher, url)
                if err:
                    errors.append("%s: %s" % (name, err))
                    continue
                rows, reason = _parse_gdelt(payload, name, remaining, seen)
            elif kind == "rss":
                text, err = _fetch_text(fetcher, url)
                if err:
                    errors.append("%s: %s" % (name, err))
                    continue
                rows, reason = _parse_rss(text, name, remaining, seen)
            else:
                errors.append("%s: 不支持的数据源类型 %s" % (name, kind or "空"))
                continue
            if reason:
                errors.append("%s: %s" % (name, reason))
            articles.extend(rows)
        except Exception as exc:
            errors.append("%s: 采集失败 %s: %s" % (name, type(exc).__name__, exc))
            logger.debug("[PublicOpinion] 数据源 %s 失败: %s", name, exc)
        finally:
            pause = getattr(fetcher, "pause", None)
            if callable(pause):
                try:
                    pause()
                except Exception:
                    pass
    return articles[:cap], errors
