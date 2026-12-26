from typing import List, Dict, Any, Optional
from models.article import Article
import logging
from utils.ai_client import get_ai_client

logger = logging.getLogger(__name__)


class EventClusterService:
    """事件聚类服务 - 使用 AI 进行事件归并"""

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
            return clusters
        except Exception as e:
            logger.error(f"聚类失败: {e}")
            return []

    @staticmethod
    async def _call_ai(prompt: str) -> str:
        """调用 AI API（多模型自动切换）"""
        ai_client = get_ai_client()
        return await ai_client.call(
            prompt=prompt,
            system_prompt="你是专业的舆情分析专家，擅长事件识别与分类。",
            temperature=0.3
        )
