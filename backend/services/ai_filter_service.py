import os
import json
import logging
import time
import re
import requests
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

load_dotenv(dotenv_path=os.path.join(BACKEND_DIR, ".env"))

logger = logging.getLogger("AIFilter")

LOG_DIR = os.path.join(BACKEND_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)

_ai_handler = logging.FileHandler(os.path.join(LOG_DIR, "ai_filter.log"), encoding="utf-8")
_ai_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
logger.addHandler(_ai_handler)
logger.setLevel(logging.INFO)

SYSTEM_PROMPT = """You are a strict relevance filter for a Chinese public safety monitoring system.
You will receive a numbered list of social media posts.

Keep a post as relevant ONLY if it is directly about a real-world public-safety related event, such as:
- severe weather warnings or impacts
- natural disasters
- accidents
- traffic disruptions caused by disasters
- public health incidents
- emergency response or official risk alerts

Mark a post as irrelevant if it is any of the following:
- metaphorical or emotional use of words like 暴雨, 风暴, 地震, 爆炸
- fandom, supertopic, celebrity, entertainment, poetry, lyrics, romance, mood expression
- generic daily chatter, personal feelings, jokes, repost bait, marketing copy
- content where the keyword appears incidentally but the post is not about an actual event

Be conservative for monitoring quality: if uncertain, mark it as irrelevant.

Reply ONLY with a JSON array of irrelevant numeric IDs.
Examples:
[]
[2,5,7]
Do not output any explanation or extra text.
"""


def _parse_sse_response(text: str) -> Optional[Dict]:
    """将 SSE 流式响应 (data: ...) 拼合为一个完整的 completion 对象"""
    content_parts = []
    full_response = None
    for line in text.split("\n"):
        line = line.strip()
        if not line or line == "data: [DONE]":
            continue
        if line.startswith("data: "):
            try:
                chunk = json.loads(line[6:])
                if "choices" in chunk and chunk["choices"]:
                    for choice in chunk["choices"]:
                        delta = choice.get("delta", {})
                        if "content" in delta and delta["content"]:
                            content_parts.append(delta["content"])
                if "usage" in chunk:
                    full_response = chunk
            except json.JSONDecodeError:
                pass
    if full_response or content_parts:
        result: Dict[str, Any] = {
            "choices": [{"message": {"content": "".join(content_parts), "role": "assistant"}}]
        }
        if full_response and "usage" in full_response:
            result["usage"] = full_response["usage"]
        return result
    return None


def _parse_api_response(resp_text: str) -> Optional[Dict]:
    """自动识别 JSON / SSE 两种格式并解析"""
    if resp_text.strip().startswith("data: "):
        return _parse_sse_response(resp_text)
    try:
        return json.loads(resp_text)
    except json.JSONDecodeError:
        return None


def _extract_irrelevant_ids(reply: str) -> set[int]:
    """解析模型返回的不相关编号，兼容 JSON 数组/对象、NONE、逗号分隔等格式"""
    text = (reply or "").strip()
    if not text:
        return set()

    if text.upper() == "NONE":
        return set()

    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return {int(x) for x in parsed if isinstance(x, int) or (isinstance(x, str) and x.isdigit())}
        if isinstance(parsed, dict):
            for key in ("irrelevant_ids", "ids", "filtered_ids"):
                value = parsed.get(key)
                if isinstance(value, list):
                    return {int(x) for x in value if isinstance(x, int) or (isinstance(x, str) and x.isdigit())}
    except json.JSONDecodeError:
        pass

    return {int(x) for x in re.findall(r"\d+", text)}


class AIFilter:
    """AI 内容过滤器"""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: int = 60,
    ):
        self.base_url = (base_url or os.getenv("AI_BASE_URL", "https://api.killerbest.com/v1")).rstrip("/")
        self.api_key = api_key or os.getenv("AI_API_KEY", "")
        self.model = model or os.getenv("AI_MODEL", "g2api-grok-4.1-fast")
        self.timeout = timeout

    def _build_numbered_list(self, items: List[Dict[str, Any]]) -> str:
        """将数据列表构建为带编号的文本"""
        lines = []
        for i, item in enumerate(items, start=1):
            content = item.get("content", "").strip()
            keyword = item.get("keyword", "")
            platform = item.get("platform", "")
            lines.append(f"{i}. [{platform}][关键词:{keyword}] {content[:300]}")
        return "\n".join(lines)

    def _call_api(self, user_message: str) -> str:
        """调用 OpenAI 格式 API"""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            "temperature": 0.0,
            "max_tokens": 8192,
        }
        logger.info(f"AI 请求地址: {self.base_url}/chat/completions")
        logger.info(f"AI 请求体: {json.dumps(payload, ensure_ascii=False)}")
        resp = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        logger.info(f"AI 原始响应体: {resp.text}")
        data = _parse_api_response(resp.text)
        if not data or not data.get("choices"):
            raise ValueError(f"无法解析 API 响应 (前 200 字节): {resp.text[:200]}")
        choice = data["choices"][0]
        finish_reason = choice.get("finish_reason")
        content = choice["message"].get("content", "").strip()
        logger.info(f"AI finish_reason: {finish_reason}")
        logger.info(f"AI 解析后内容: {content}")
        if finish_reason == "length" or not content:
            raise ValueError(f"AI 返回内容为空或被截断: finish_reason={finish_reason}, content={content!r}")
        return content

    def filter(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        过滤列表，返回 AI 认为相关的条目。
        同时在每条数据上添加 ai_passed / ai_filter_ids 字段。
        """
        if not items:
            return items

        if not self.api_key:
            logger.warning("AI_API_KEY 未配置，跳过 AI 过滤，全部通过")
            for item in items:
                item["ai_passed"] = True
                item["ai_filter_reason"] = "no_api_key"
            return items

        numbered_text = self._build_numbered_list(items)
        logger.info(f"发送 {len(items)} 条数据给 AI 过滤，model={self.model}")
        logger.info(f"AI 编号内容列表:\n{numbered_text}")

        t0 = time.time()
        try:
            reply = self._call_api(numbered_text)
        except ValueError as e:
            logger.error(f"AI 返回无效: {e}")
            raise
        except requests.RequestException as e:
            logger.error(f"AI API 调用失败: {e}")
            raise

        elapsed = round(time.time() - t0, 2)

        irrelevant_ids = _extract_irrelevant_ids(reply)

        logger.info(
            f"AI 返回耗时 {elapsed}s，原始回复: [{reply}]，"
            f"不相关编号: {sorted(irrelevant_ids)}，"
            f"过滤掉 {len(irrelevant_ids)}/{len(items)} 条"
        )

        passed = []
        for i, item in enumerate(items, start=1):
            if i in irrelevant_ids:
                item["ai_passed"] = False
                item["ai_filter_reason"] = f"AI flagged as irrelevant (id={i})"
                logger.info(f"  [过滤] #{i}: {item.get('content','')[:50]}")
            else:
                item["ai_passed"] = True
                item["ai_filter_reason"] = None
                passed.append(item)

        logger.info(f"过滤完成，保留 {len(passed)}/{len(items)} 条数据")
        return passed

    def filter_with_all(self, items: List[Dict[str, Any]]) -> tuple[List[Dict], List[Dict]]:
        """
        返回 (通过列表, 全部标注列表)
        全部标注列表包含 ai_passed 字段，用于数据库存储
        """
        annotated = list(items)
        passed = self.filter(annotated)
        return passed, annotated
