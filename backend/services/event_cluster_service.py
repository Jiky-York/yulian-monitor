import re
from typing import List, Dict, Any, Optional
from models.article import Article
import logging
from utils.ai_client import get_ai_client

logger = logging.getLogger(__name__)


class EventClusterService:
    """事件聚类服务 - AI 优先，AI 不可用时用本地规则归并真实文章"""

    # 本地规则：官方速报 / 舆情话题本身即独立事件；其它社媒按关键词归并
    _SINGLE_EVENT_PLATFORMS = ("官方", "舆情")
    _TITLE_PREFIXES = ("官方速报：", "官方灾情通报：", "舆情热点：")
    _CATEGORY_WORDS = (
        ("地震灾害", ("地震", "震级", "余震", "震感", "震源", "发震")),
        ("气象灾害", ("暴雨", "台风", "洪水", "内涝", "暴雪", "干旱", "高温", "寒潮",
                    "冰雹", "龙卷风", "沙尘暴", "气象", "降雨", "积水", "溃堤", "山火", "火灾")),
        ("地质灾害", ("山体滑坡", "泥石流", "滑坡", "塌方", "火山", "海啸", "地陷", "塌陷")),
        ("舆情事件", ("舆情", "热点", "热议", "讨论", "传播", "关注", "话题", "舆论", "风暴")),
    )
    _HIGH_RISK_WORDS = ("重大", "伤亡", "海啸", "火山", "暴雨")
    _RISK_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    _MAG_RE = re.compile(r"M\s*(\d+(?:\.\d+)?)\s*级", re.IGNORECASE)
    _MAG_ALT_RE = re.compile(r"震级\s*(\d+(?:\.\d+)?)")
    _ATTENTION_RE = re.compile(r"关注\s*(\d+)")
    _DISCUSSION_RE = re.compile(r"讨论\s*(\d+)")

    @staticmethod
    def _parse_clusters(raw_result: str) -> List[Dict[str, Any]]:
        """兼容解析模型返回的聚类 JSON"""
        import json

        candidates = [raw_result]
        stripped = raw_result.strip()
        if stripped.startswith("```"):
            stripped = stripped.strip("`")
            if stripped.lower().startswith("json"):
                stripped = stripped[4:]
            candidates.append(stripped.strip())

        start = raw_result.find("[")
        end = raw_result.rfind("]")
        if start != -1 and end != -1 and end > start:
            candidates.append(raw_result[start : end + 1])

        for text in candidates:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                continue

        raise ValueError("聚类结果不是合法JSON数组")

    @staticmethod
    def _valid_clusters(clusters: Any) -> bool:
        """AI 结果必须是非空且带合法 article_ids 的数组，否则走本地兜底"""
        if not isinstance(clusters, list) or not clusters:
            return False
        for cluster in clusters:
            if not isinstance(cluster, dict):
                return False
            ids = cluster.get("article_ids")
            if not isinstance(ids, (list, tuple)) or not ids:
                return False
            if not all(isinstance(i, int) or (isinstance(i, str) and i.isdigit()) for i in ids):
                return False
        return True

    @staticmethod
    def _clean_text(value: Any) -> str:
        return str(value or "").strip()

    @staticmethod
    def _local_title_text(article: Article) -> str:
        """去掉官方/舆情前缀后的正文，作为标题与摘要的同一来源文本"""
        content = EventClusterService._clean_text(getattr(article, "content", ""))
        for prefix in EventClusterService._TITLE_PREFIXES:
            if content.startswith(prefix):
                content = content[len(prefix):].strip()
                break
        return content or EventClusterService._clean_text(getattr(article, "keyword", "")) or "未命名事件"

    @staticmethod
    def _local_title(article: Article, text: str, used_titles: set) -> str:
        """截断约 80 字；极少数截断后撞车时用真实关键词/ID 补足，避免同名事件"""
        title = text[:80].strip() or "未命名事件"
        if title in used_titles:
            keyword = EventClusterService._clean_text(getattr(article, "keyword", ""))[:32]
            suffix = keyword or "文章%s" % EventClusterService._clean_text(getattr(article, "id", ""))
            head = text[:max(1, 80 - len(suffix) - 2)].strip()
            title = "%s（%s）" % (head, suffix)
            seq = 2
            while title in used_titles:
                tail = "（%d）" % seq
                title = "%s%s" % (text[:max(1, 80 - len(tail))].strip(), tail)
                seq += 1
        used_titles.add(title)
        return title

    @staticmethod
    def _local_category(text: str, platform: str) -> str:
        for category, words in EventClusterService._CATEGORY_WORDS:
            if any(word in text for word in words):
                return category
        return "舆情事件" if platform == "舆情" else "其他"

    @staticmethod
    def _local_risk_level(text: str) -> str:
        """震级 / 关注讨论量级 / 高危词三个信号取最高档，默认 low"""
        level = "low"

        def bump(candidate: str) -> None:
            nonlocal level
            if EventClusterService._RISK_RANK[candidate] > EventClusterService._RISK_RANK[level]:
                level = candidate

        try:
            magnitudes = [float(x) for x in EventClusterService._MAG_RE.findall(text)]
            magnitudes += [float(x) for x in EventClusterService._MAG_ALT_RE.findall(text)]
        except (TypeError, ValueError):
            magnitudes = []
        if magnitudes:
            magnitude = max(magnitudes)
            if magnitude >= 7:
                bump("critical")
            elif magnitude >= 6:
                bump("high")
            elif magnitude >= 4.5:
                bump("medium")

        heat_values = [int(x) for x in EventClusterService._ATTENTION_RE.findall(text)]
        heat_values += [int(x) for x in EventClusterService._DISCUSSION_RE.findall(text)]
        heat = max(heat_values) if heat_values else 0
        if heat >= 1000:
            bump("critical")
        elif heat >= 100:
            bump("high")
        elif heat >= 10:
            bump("medium")

        high_hits = sum(1 for word in EventClusterService._HIGH_RISK_WORDS if word in text)
        if high_hits >= 2:
            bump("critical")
        elif high_hits == 1:
            bump("high")
        return level

    @staticmethod
    def _local_clusters(articles: List[Article]) -> List[Dict[str, Any]]:
        """本地规则聚类：官方/舆情一条一事件，其余社媒按 keyword 归并；覆盖全部文章。"""
        groups = []
        keyword_groups = {}
        for article in articles or []:
            platform = EventClusterService._clean_text(getattr(article, "platform", ""))
            if platform in EventClusterService._SINGLE_EVENT_PLATFORMS:
                groups.append([article])
                continue
            content = EventClusterService._clean_text(getattr(article, "content", ""))
            key = EventClusterService._clean_text(getattr(article, "keyword", "")) or content[:24]
            keyword_groups.setdefault(key or "未分类", []).append(article)
        groups.extend(keyword_groups.values())

        clusters = []
        used_titles = set()
        for group in groups:
            first = group[0]
            text = EventClusterService._local_title_text(first)
            pieces = []
            for article in group:
                pieces.append(EventClusterService._local_title_text(article))
                pieces.append(EventClusterService._clean_text(getattr(article, "keyword", "")))
            combined = " ".join(piece for piece in pieces if piece)
            platform = EventClusterService._clean_text(getattr(first, "platform", ""))
            clusters.append({
                "event_title": EventClusterService._local_title(first, text, used_titles),
                "summary": text[:160],
                "article_ids": [article.id for article in group],
                "category": EventClusterService._local_category(combined, platform),
                "risk_level": EventClusterService._local_risk_level(combined),
            })
        return clusters

    @staticmethod
    async def cluster_articles(articles: List[Article]) -> List[Dict[str, Any]]:
        """
        对文章进行聚类，识别出事件
        
        返回格式:
        [
            {
                "event_title": "某地发生地震",
                "summary": "事件摘要",
                "article_ids": [1, 2, 3],
                "category": "突发事件",
                "risk_level": "high"
            }
        ]
        """
        if not articles:
            return []
        
        article_texts = [
            f"ID:{a.id} | {a.platform} | {a.content[:200]}"
            for a in articles[:50]
        ]
        
        prompt = f"""你是舆情事件聚类专家。请分析以下文章列表，将相同事件的文章归类到一起。

文章列表:
{chr(10).join(article_texts)}

请识别出不同的事件，并按以下 JSON 格式返回（只返回 JSON，不要其他内容）:
[
  {{
    "event_title": "事件标题",
    "summary": "一句话摘要",
    "article_ids": [1, 2, 3],
    "category": "事件分类",
    "risk_level": "low|medium|high|critical"
  }}
]

分类标准:
- 如果多篇文章讨论同一具体事件（时间、地点、主体相同），归为一个事件
- 风险等级根据内容敏感度、传播量、情绪判断
"""
        
        try:
            result = await EventClusterService._call_ai(prompt)
            clusters = EventClusterService._parse_clusters(result)
            if not EventClusterService._valid_clusters(clusters):
                raise ValueError("AI聚类结果为空或结构非法")
            return clusters
        except Exception as e:
            logger.warning("AI聚类失败或结果不可用，改用本地规则聚类（%d 篇文章）: %s", len(articles), e)
            return EventClusterService._local_clusters(articles)

    @staticmethod
    async def _call_ai(prompt: str) -> str:
        """调用 AI API（多模型自动切换）"""
        ai_client = get_ai_client()
        return await ai_client.call(
            prompt=prompt,
            system_prompt="你是专业的舆情分析专家，擅长事件识别与分类。",
            temperature=0.3
        )
