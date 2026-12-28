"""
事件概括与重分类服务（纯规则、确定性，无 AI 调用、无新增依赖）。

把爬取来的多语言长标题概括成 <=24 字的短中文标题、<=60 字的中文摘要，
重分类到固定 7 类，并按类别配 Wikimedia Commons 的公开类别示意图。
这里只做文本抽取与截断，不生成任何原文没有的事实（时间/地点/量级均来自原文）。

image_url 指向的是「类别示意图」（Earthquake / Wildfire / Volcano / Flood /
Newspapers 等公开示意图），不是事件现场照片，也不是伪造数据。
"""
import re
from typing import Dict, Iterable, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.event import Event

MAX_TITLE = 30
MAX_SUMMARY = 60

# Wikimedia Commons 按类别选取的公开类别示意图（HTTP 200 image/jpeg，可直接用于 <img>）
_IMAGE_BASE = "https://commons.wikimedia.org/wiki/Special:FilePath/%s.jpg?width=320"
CATEGORY_IMAGES: Dict[str, str] = {
    "地震灾害": _IMAGE_BASE % "Earthquake",
    "山火": _IMAGE_BASE % "Wildfire",
    "火山": _IMAGE_BASE % "Volcano",
    "气象灾害": _IMAGE_BASE % "Flood",
    "地质灾害": _IMAGE_BASE % "Flood",
    "舆情热点": _IMAGE_BASE % "Newspapers",
    "其他": _IMAGE_BASE % "Newspapers",
}
CATEGORIES: Tuple[str, ...] = tuple(CATEGORY_IMAGES)

# 内容关键词优先级：越靠前越优先，舆情词放最后，避免「暴雨风暴」被判成舆情
_CATEGORY_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("地震灾害", ("级地震", "震级", "发震", "震源", "余震", "震感", "地震", "震后", "seismic")),
    ("火山", ("火山灾情", "火山喷发", "火山", "volcano", "eruption")),
    ("山火", ("山火", "森林火灾", "林火", "野火", "wildfire", "火灾")),
    ("气象灾害", ("暴雨风暴", "海冰灾情", "暴雨", "台风", "洪水", "内涝", "暴雪", "干旱",
                "高温", "寒潮", "冰雹", "龙卷风", "沙尘暴", "气象", "降雨", "积水",
                "溃堤", "热带气旋", "cyclone", "storm", "flood")),
    ("地质灾害", ("山体滑坡", "泥石流", "滑坡", "塌方", "地陷", "塌陷", "海啸", "landslide")),
    ("舆情热点", ("舆情热点", "舆情事件", "舆情", "热点", "热议", "讨论", "话题",
                "舆论", "传播", "关注", "hacker news", "来源")),
)
# 旧分类名（聚类服务/AI 输出）到 7 类的归一
_CATEGORY_ALIASES: Dict[str, str] = {
    "舆情事件": "舆情热点", "舆情": "舆情热点", "舆论": "舆情热点", "热点": "舆情热点",
    "地震": "地震灾害", "气象": "气象灾害", "地质": "地质灾害",
    "火灾": "山火", "森林火灾": "山火", "火山灾情": "火山",
}

_USGS_MARKERS = ("级地震", "震级", "发震时刻", "震源深度")
_EONET_MARKERS = ("官方灾情通报", "山火", "火山灾情", "暴雨风暴", "海冰灾情")
_EONET_LABELS = {"山火": "山火", "火山灾情": "火山", "暴雨风暴": "暴雨风暴", "海冰灾情": "海冰"}
_TOPIC_PREFIXES = ("官方速报：", "官方灾情通报：", "舆情热点：", "现场视频：", "突发：", "快讯：")
_GENERIC_DISASTER_WORDS = ("地震", "暴雨", "洪水", "台风", "山火", "火山", "滑坡", "泥石流", "内涝")

_WS_RE = re.compile(r"\s+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
# 中文灾害词：用于判定「舆情话题里出现英文 storm/flood/volcano 等普通词」不是真灾情
_ZH_DISASTER_WORDS = tuple(
    word for _, words in _CATEGORY_RULES[:5] for word in words if _CJK_RE.search(word)
)
_PAREN_RE = re.compile(r"[（(].*$")
_MAG_RE = re.compile(r"M\s*(\d+(?:\.\d+)?)\s*级", re.IGNORECASE)
_MAG_ALT_RE = re.compile(r"震级\s*(\d+(?:\.\d+)?)")
_PLACE_RE = re.compile(r"(?:官方速报[：:])?\s*(.+?)\s*发生\s*M?\s*\d")
_PLACE_ALT_RE = re.compile(r"官方速报[：:]\s*(.+?)\s*发生")
_PLACE_KEYWORD_RE = re.compile(r"^地震\s+(.+)$")
_DEPTH_RE = re.compile(r"震源深度\s*(\d+(?:\.\d+)?)\s*km")
_TIME_RE = re.compile(r"(?:发震时刻|发生时刻)\s*([0-9TZz:.\-+]+)")
_COORD_RE = re.compile(r"经纬度\s*([^）)]+)")
_SOURCE_RE = re.compile(r"来源\s*([^，,）)]+)")
_ATTENTION_RE = re.compile(r"关注\s*(\d+)")
_DISCUSSION_RE = re.compile(r"讨论\s*(\d+)")
_OPINION_TOPIC_RE = re.compile(r"舆情热点[：:]\s*(.+?)(?=[（(]|$)")
_EONET_TOPIC_RE = re.compile(r"官方灾情通报[：:]\s*(.+?)(?=[（(]|$)")
_ISO_RE = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})")
_ZH_PLACE_RE = re.compile(r"[\u4e00-\u9fff]{2,6}(?:省|市|县|区|镇|州|村)")
# 原文中出现的真实事件时刻：ISO（含秒/毫秒/时区）、「发震(时刻) YYYY-MM-DD ...」、
# 「YYYY-MM-DD HH:MM:SS」以及概括摘要里的「发震 YYYY-MM-DD HH:MM UTC」
_EVENT_TIME_RE = re.compile(
    r"(?:(?:发震时刻|发震|发生时刻|发生)\s*[:：]?\s*)?"
    r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})"
    r"(?::\d{2})?(?:\.\d+)?(?:Z|UTC|[+-]\d{2}:?\d{2})?"
)
# 已带时间消歧后缀的标题：重跑时不再追加
_TIME_SUFFIX_RE = re.compile(r"·\s*\d{2}-\d{2}\s+\d{2}时\s*$")

# 英文地名后缀 -> 中文地名（CA 按需求映射为「美国加州」）
_REGION_ZH = {
    "CA": "美国加州", "California": "美国加州",
    "Alaska": "美国阿拉斯加", "Hawaii": "美国夏威夷",
    "Puerto Rico": "波多黎各", "Nevada": "美国内华达",
    # USGS 地名以「..., China」结尾时是境内速报，不能再统一标成「境外」
    "China": "中国境内",
}


def _clean(value) -> str:
    """只做去空白，不改动原文内容"""
    return _WS_RE.sub(" ", str(value or "")).strip()


def _clip(text: str, limit: int) -> str:
    """按字符截断，超长时以省略号收尾，不会截断 Unicode 字符"""
    value = _clean(text)
    if len(value) <= limit:
        return value
    return value[:max(1, limit - 1)].rstrip() + "…"


def _clip_clean(text: str, limit: int) -> str:
    """标题专用截断：不加省略号，尽量停在词边界，避免在短标题里留下英文残词。"""
    value = _clean(text)
    if len(value) <= limit:
        return value.strip(" ，,、；;:：-")
    head = value[:limit].rstrip()
    if re.search(r"[A-Za-z]", head):
        cut = head.rfind(" ")
        if cut >= max(6, limit // 2):
            head = head[:cut]
    return head.strip(" ，,、；;:：-")


def _clip_clause(text: str, limit: int) -> str:
    """中文正文按分句截断，避免标题停在半个词上"""
    value = _clean(text)
    if len(value) <= limit:
        return value
    head = value[:limit]
    cut = max(head.rfind(p) for p in ("，", "；", "。", "、", ","))
    return head[:cut].rstrip("，；。、,") if cut >= max(8, limit // 2) else _clip_clean(value, limit)


def _first_group(patterns: Iterable[re.Pattern], *texts: str) -> str:
    for pattern in patterns:
        for text in texts:
            match = pattern.search(text)
            if match:
                return _clean(match.group(1))
    return ""


def _first_match(pattern: re.Pattern, *texts: str) -> str:
    for text in texts:
        match = pattern.search(text)
        if match:
            return _clean(match.group(1))
    return ""


def _has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text))


def _time_suffix(*texts: str) -> str:
    """从原文里识别真实事件时刻，返回 ' · MM-DD HH时'；无时刻返回空串。

    只匹配原文自带的日期时间字符串，绝不使用当前时间冒充事件时间。
    """
    for text in texts:
        match = _EVENT_TIME_RE.search(text or "")
        if match:
            return " · %s-%s %s时" % (match.group(2), match.group(3), match.group(4))
    return ""


def _disambiguate(title: str, *texts: str) -> str:
    """给重复短标题追加真实时刻后缀；已有后缀则原样返回，保证重跑幂等。"""
    value = _clean(title)
    if not value or _TIME_SUFFIX_RE.search(value):
        return value
    suffix = _time_suffix(*texts)
    if not suffix:
        return value
    return _clip_clean(value, MAX_TITLE - len(suffix)) + suffix


def _strip_meta(text: str) -> str:
    """去掉前缀与括号内的来源/量级等元数据，保留真实正文"""
    value = _clean(text)
    for prefix in _TOPIC_PREFIXES:
        if value.startswith(prefix):
            value = value[len(prefix):].strip()
            break
    return _PAREN_RE.sub("", value).strip(" ：:，,、")


def _iso_utc(value: str) -> str:
    """把真实 ISO 时刻压成 'YYYY-MM-DD HH:MM'（原文以 Z 结尾即 UTC）"""
    match = _ISO_RE.match(value)
    return "%s %s" % (match.group(1), match.group(2)) if match else _clip(value, 19)


def _normalize_place(place: str) -> str:
    """USGS 英文地名归一：CA->美国加州；其它英文名取短名并加「境外」前缀"""
    value = _clean(place).strip(" ：:，,（）()")
    of_match = re.search(r"\bof\s+(.+)$", value, re.IGNORECASE)
    if of_match:
        value = _clean(of_match.group(1))
    if not value:
        return "未知地区"
    if _has_cjk(value) and not re.search(r"[A-Za-z]{3,}", value):
        return _clip_clean(value, 10)
    if value in _REGION_ZH:
        return _REGION_ZH[value]
    parts = [_clean(part) for part in value.split(",") if _clean(part)]
    last = parts[-1] if parts else value
    if last in _REGION_ZH:
        return _REGION_ZH[last]
    # 未知英文地名不再拼进标题：用统一的中文「境外」标签，避免 "境外Northern…" 这类残词
    return "境外"


def _zh_terms(text: str) -> Tuple[str, str]:
    """识别中文地名 / 灾害词（无其它来源标记时的兜底线索）"""
    place_match = _ZH_PLACE_RE.search(text)
    place = place_match.group(0) if place_match else ""
    disaster = next((word for word in _GENERIC_DISASTER_WORDS if word in text), "")
    return place, disaster


def _detect_source(text: str, category: str, keyword: str) -> str:
    """来源类型：USGS 速报 / EONET 灾情通报 / 舆情热点 / 中文地名灾害 / 其他"""
    haystack = " ".join(part for part in (text, keyword) if part)
    if any(marker in haystack for marker in _USGS_MARKERS):
        return "usgs"
    if any(marker in haystack for marker in _EONET_MARKERS):
        return "eonet"
    if ("舆情热点" in haystack or "舆情" in category
            or keyword.startswith("舆情 ") or ("来源" in haystack and "关注" in haystack)):
        return "opinion"
    place, disaster = _zh_terms(haystack)
    if place or (disaster and _has_cjk(haystack)):
        return "zh_disaster"
    return "other"


def _classify(text: str, category: str = "", keyword: str = "") -> str:
    """按内容关键词优先级重分类到固定 7 类；无命中时用旧分类归一兜底"""
    haystack = " ".join(part for part in (text, keyword) if part).lower()
    for name, words in _CATEGORY_RULES:
        if any(word in haystack for word in words):
            return name
    normalized = category if category in CATEGORIES else _CATEGORY_ALIASES.get(category, "")
    return normalized or "其他"


def _already_summarized(title: str, summary: str, category: str) -> bool:
    """已是短中文标题 + 7 类之一：直接保持原值，保证重跑幂等、不产生乱码"""
    if not (category in CATEGORIES and 0 < len(title) <= MAX_TITLE
            and _has_cjk(title) and not any(p in title for p in _TOPIC_PREFIXES)):
        return False
    # 旧规则留下的省略号 / 纯量级标签标题允许重跑修正，修好后仍是幂等
    if "…" in title or re.search(r"关注\d+$", title):
        return False
    # 舆情话题的英文词（如 Storms / flood / volcano）曾被误判成灾害时，允许重跑修正
    if title.startswith("舆情热议 · "):
        return category == "舆情热点"
    return True


def _usgs_result(title: str, summary: str, keyword: str) -> Tuple[str, str]:
    """USGS 速报：抽取地点、震级、深度、发震时刻"""
    place_raw = _first_group((_PLACE_RE, _PLACE_ALT_RE), summary, title)
    if not place_raw and keyword:
        place_raw = _first_group((_PLACE_KEYWORD_RE,), keyword)
    place = _normalize_place(place_raw)
    mag_raw = _first_group((_MAG_RE, _MAG_ALT_RE), summary, title)
    try:
        mag_title = "%.1f" % float(mag_raw)
    except (TypeError, ValueError):
        mag_title = ""
    short_title = ("%s M%s 地震速报" % (_clip_clean(place, 10), mag_title)) if mag_title \
        else "%s 地震速报" % _clip_clean(place, 12)

    parts = ["官方速报：%s发生M%s级地震" % (_clip(place, 12), mag_raw or "未知")]
    depth = _first_match(_DEPTH_RE, summary, title)
    if depth:
        try:
            parts.append("震源深度%.1fkm" % float(depth))
        except ValueError:
            pass
    raw_time = _first_match(_TIME_RE, summary, title)
    if raw_time:
        parts.append("发震%sUTC" % _iso_utc(raw_time))
    coords = _first_match(_COORD_RE, summary, title)
    if coords:
        parts.append("经纬度%s" % _clip(coords, 20))
    return short_title, _clip("；".join(parts), MAX_SUMMARY)


def _eonet_result(title: str, summary: str, keyword: str) -> Tuple[str, str]:
    """EONET 灾情通报：抽取事件名与中文类别、发生时刻、经纬度"""
    haystack = " ".join(part for part in (title, summary, keyword) if part)
    category_word = next((name for name in _EONET_LABELS if name in haystack), "")
    label = _EONET_LABELS.get(category_word, "灾情")
    topic = _first_group((_EONET_TOPIC_RE,), summary, title) or _strip_meta(title)
    if keyword:
        cleaned_keyword = _clean(keyword)
        for name in _EONET_LABELS:
            if cleaned_keyword.startswith(name):
                cleaned_keyword = cleaned_keyword[len(name):].strip()
                if not category_word:
                    category_word = name
                    label = _EONET_LABELS[name]
                break
        if not topic or topic == keyword:
            topic = cleaned_keyword
    topic = _strip_meta(topic) or "未命名灾情"
    prefix = (label or "灾情") + " · "

    parts = ["官方灾情通报：%s" % _clip(topic, 20), "类别%s" % category_word]
    raw_time = _first_match(_TIME_RE, summary, title)
    if raw_time:
        parts.append("发生%s" % _iso_utc(raw_time))
    coords = _first_match(_COORD_RE, summary, title)
    if coords:
        parts.append("经纬度%s" % _clip(coords, 20))
    return prefix + _clip_clean(topic, MAX_TITLE - len(prefix)), _clip("；".join(parts), MAX_SUMMARY)


def _opinion_result(title: str, summary: str, keyword: str) -> Tuple[str, str]:
    """舆情热点：抽取话题名、真实来源与关注/讨论量"""
    topic = _first_group((_OPINION_TOPIC_RE,), summary, title) or _strip_meta(title)
    if keyword.startswith("舆情 ") and len(_clean(keyword[3:])) > len(topic):
        topic = _clean(keyword[3:])
    topic = _strip_meta(topic) or "未命名话题"
    prefix = "舆情热议 · "

    parts = ["舆情热点：%s" % _clip(topic, 24)]
    source = _first_match(_SOURCE_RE, summary, title)
    if source:
        parts.append("来源%s" % _clip(source, 20))
    attention = _first_match(_ATTENTION_RE, summary, title)
    if attention:
        parts.append("关注%s" % attention)
    discussion = _first_match(_DISCUSSION_RE, summary, title)
    if discussion:
        parts.append("讨论%s条" % discussion)
    # 英文话题按词边界截断、不加省略号；区分度由真实事件时刻后缀提供
    return prefix + _clip_clean(topic, MAX_TITLE - len(prefix)), _clip("；".join(parts), MAX_SUMMARY)


def _generic_result(title: str, summary: str, keyword: str) -> str:
    """中文地名/灾害词或其它文本：保留真实正文，只做清洗与截断"""
    cleaned = _strip_meta(title)
    detail = _strip_meta(summary) if summary else ""
    if len(detail) > len(cleaned):
        cleaned_body = detail
    else:
        cleaned_body = cleaned
    if not cleaned:
        cleaned = _strip_meta(keyword) or "未命名事件"
    if not _has_cjk(cleaned):
        cleaned = "事件速览 · " + _clip_clean(_strip_meta(cleaned), MAX_TITLE - len("事件速览 · "))
    else:
        cleaned = _clip_clause(cleaned, MAX_TITLE)
    if not cleaned_body:
        cleaned_body = cleaned
    return cleaned


def summarize(title: str = "", summary: str = "", category: str = "",
              keyword: str = "", time_hint: str = "") -> Dict[str, str]:
    """纯规则概括：返回 {"title", "summary", "category", "image_url"}"""
    title, summary, category, keyword = (_clean(title), _clean(summary),
                                         _clean(category), _clean(keyword))
    # 已是本服务产出的短中文标题：摘要/分类不变，仅按原文真实时刻补一次消歧后缀
    if _already_summarized(title, summary, category):
        return {
            "title": _disambiguate(title, summary, title),
            "summary": _clip(summary, MAX_SUMMARY),
            "category": category,
            "image_url": CATEGORY_IMAGES[category],
        }

    text = " ".join(part for part in (title, summary, keyword) if part)
    source = _detect_source(text, category, keyword)
    category_out = _classify(text, category, keyword)
    # 舆情话题以中文灾害词为准；英文普通词（storm/flood/volcano）不算灾情
    if source == "opinion" and not any(word in text for word in _ZH_DISASTER_WORDS):
        category_out = "舆情热点"

    if source == "usgs":
        short_title, short_summary = _usgs_result(title, summary, keyword)
    elif source == "eonet":
        short_title, short_summary = _eonet_result(title, summary, keyword)
    elif source == "opinion":
        short_title, short_summary = _opinion_result(title, summary, keyword)
    else:
        short_title = _generic_result(title, summary, keyword)
        short_summary = _clip(_strip_meta(summary) or _strip_meta(title) or short_title,
                              MAX_SUMMARY)

    return {
        "title": _disambiguate(_clip_clean(short_title, MAX_TITLE) or "未命名事件",
                              summary, title, keyword, time_hint),
        "summary": _clip(short_summary, MAX_SUMMARY),
        "category": category_out,
        "image_url": CATEGORY_IMAGES[category_out],
    }


async def recategorize_events(db: AsyncSession, limit: int = 20000) -> dict:
    """批量概括/重分类历史事件（按 id 倒序），一次 commit；重复执行结果稳定"""
    rows = await db.execute(select(Event).order_by(Event.id.desc()).limit(max(0, int(limit))))
    events = list(rows.scalars().all())
    categories: Dict[str, int] = {}
    for event in events:
        result = summarize(
            title=event.title or "",
            summary=event.summary or "",
            category=event.category or "",
            time_hint=event.first_seen_at.isoformat() if event.first_seen_at else "",
        )
        event.title = result["title"]
        event.summary = result["summary"]
        event.category = result["category"]
        event.image_url = result["image_url"]
        categories[result["category"]] = categories.get(result["category"], 0) + 1
    await db.commit()
    return {"updated": len(events), "categories": categories, "scanned": len(events)}
