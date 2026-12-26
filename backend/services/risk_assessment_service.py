from typing import Dict, Any
import logging
import json
from utils.ai_client import get_ai_client

logger = logging.getLogger(__name__)


class RiskAssessmentService:
    """风险评估服务 - AI 驱动的风险研判"""

    @staticmethod
    def _parse_json_result(raw_result: str) -> Dict[str, Any]:
        """兼容解析 AI 返回的 JSON（允许包含前后说明文本）"""
        try:
            return json.loads(raw_result)
        except json.JSONDecodeError:
            start = raw_result.find("{")
            end = raw_result.rfind("}")
            if start != -1 and end != -1 and end > start:
                return json.loads(raw_result[start : end + 1])
            raise

    @staticmethod
    async def assess_event_risk(
        event_title: str,
        event_summary: str,
        article_count: int,
        heat_score: float,
        sentiment_score: float,
    ) -> Dict[str, Any]:
        """
        评估事件风险等级
        
        返回:
        {
            "risk_level": "low|medium|high|critical",
            "risk_score": 0-100,
            "risk_factors": ["因素1", "因素2"],
            "suggestions": ["建议1", "建议2"]
        }
        """
        prompt = f"""你是舆情风险评估专家。请评估以下事件的风险等级。

事件信息:
- 标题: {event_title}
- 摘要: {event_summary}
- 文章数量: {article_count}
- 热度分数: {heat_score}
- 情感分数: {sentiment_score}

请返回 JSON 格式的风险评估（只返回 JSON）:
{{
  "risk_level": "low|medium|high|critical",
  "risk_score": 风险分数(0-100),
  "risk_factors": ["风险因素1", "风险因素2"],
  "suggestions": ["应对建议1", "应对建议2"]
}}

评估标准:
- low: 常规舆情，无明显风险
- medium: 有一定关注度，需持续监控
- high: 热度高或负面情绪强，需要重点关注
- critical: 重大敏感事件，可能引发严重后果
"""
        
        try:
            result = await RiskAssessmentService._call_ai(prompt)
            assessment = RiskAssessmentService._parse_json_result(result)
            return assessment
        except Exception as e:
            logger.error(f"风险评估失败: {e}")
            return {
                "risk_level": "low",
                "risk_score": 0,
                "risk_factors": [],
                "suggestions": []
            }

    @staticmethod
    async def generate_event_summary(
        event_title: str,
        article_contents: list[str],
    ) -> Dict[str, Any]:
        """
        生成事件摘要与关键点
        
        返回:
        {
            "one_line_summary": "一句话摘要",
            "key_points": ["要点1", "要点2", "要点3"],
            "sentiment_analysis": "情绪分析"
        }
        """
        combined_content = "\n\n".join(article_contents[:10])
        
        prompt = f"""你是舆情分析专家。请分析以下事件相关文章，生成摘要。

事件标题: {event_title}

相关文章内容:
{combined_content}

请返回 JSON 格式的分析结果（只返回 JSON）:
{{
  "one_line_summary": "一句话概括事件核心",
  "key_points": ["核心要点1", "核心要点2", "核心要点3"],
  "sentiment_analysis": "公众情绪倾向分析"
}}
"""
        
        try:
            result = await RiskAssessmentService._call_ai(prompt)
            summary = RiskAssessmentService._parse_json_result(result)
            return summary
        except Exception as e:
            logger.error(f"摘要生成失败: {e}")
            return {
                "one_line_summary": event_title,
                "key_points": [],
                "sentiment_analysis": "无法分析"
            }

    @staticmethod
    async def _call_ai(prompt: str) -> str:
        """调用 AI API（多模型自动切换）"""
        ai_client = get_ai_client()
        return await ai_client.call(
            prompt=prompt,
            system_prompt="你是专业的舆情风险评估专家。",
            temperature=0.3,
        )
