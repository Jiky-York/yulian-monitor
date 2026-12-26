"""
通用AI客户端 - 支持主模型+多备用模型自动切换
"""
import asyncio
import httpx
import logging
from typing import Optional, Dict
from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def _mask_secret(value: str) -> str:
    if not value:
        return "<empty>"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


class AIClient:
    """AI客户端 - 支持多模型自动切换"""
    
    def __init__(self, timeout: float = 90.0):
        self.timeout = timeout
        self._clients_by_loop: dict[int, httpx.AsyncClient] = {}

    def _get_client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        loop_id = id(loop)
        client = self._clients_by_loop.get(loop_id)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(timeout=self.timeout)
            self._clients_by_loop[loop_id] = client
        return client

    async def _reset_current_loop_client(self) -> None:
        loop = asyncio.get_running_loop()
        loop_id = id(loop)
        client = self._clients_by_loop.pop(loop_id, None)
        if client is not None and not client.is_closed:
            await client.aclose()

    @staticmethod
    def _should_retry_with_new_client(exc: Exception) -> bool:
        message = str(exc).lower()
        return (
            "event loop is closed" in message
            or "client has been closed" in message
            or "connection pool was closed" in message
        )
        
    async def call(
        self,
        prompt: str,
        system_prompt: str = "你是专业的舆情分析专家。",
        temperature: float = 0.5,
        max_retries: Optional[int] = None
    ) -> str:
        """
        调用AI API，自动尝试所有可用模型
        
        Args:
            prompt: 用户提示词
            system_prompt: 系统提示词
            temperature: 温度参数
            max_retries: 最大重试次数（None表示尝试所有模型）
        
        Returns:
            AI生成的文本
        
        Raises:
            RuntimeError: 所有模型都失败时抛出
        """
        models = settings.ai_models_list
        if not models:
            raise RuntimeError("未配置任何AI模型")
        
        retry_count = max_retries if max_retries is not None else len(models)
        errors = []
        
        for i, model_config in enumerate(models[:retry_count]):
            model_name = model_config.get("name", f"模型{i}")
            try:
                logger.info(f"尝试使用{model_name}: {model_config.get('model')}")
                result = await self._call_single_model(
                    model_config,
                    prompt,
                    system_prompt,
                    temperature
                )
                logger.info(f"{model_name}调用成功")
                return result
                
            except Exception as e:
                error_msg = f"{model_name}失败: {type(e).__name__}: {repr(e)}"
                logger.warning(error_msg)
                errors.append(error_msg)
                
                # 如果不是最后一个模型，继续尝试下一个
                if i < len(models) - 1 and i < retry_count - 1:
                    logger.info(f"切换到下一个备用模型...")
                    continue
        
        # 所有模型都失败
        raise RuntimeError(f"所有AI模型调用失败:\n" + "\n".join(errors))
    
    async def _call_single_model(
        self,
        model_config: Dict[str, str],
        prompt: str,
        system_prompt: str,
        temperature: float
    ) -> str:
        """调用单个AI模型"""
        base_url = model_config.get("base_url", "")
        api_key = model_config.get("api_key", "")
        model = model_config.get("model", "")
        
        if not api_key:
            raise RuntimeError("API_KEY未配置")

        api_key = api_key.strip()
        try:
            api_key.encode("ascii")
        except UnicodeEncodeError as e:
            raise RuntimeError(
                f"API_KEY 包含非 ASCII 字符，无法用于 HTTP 请求头: masked={_mask_secret(api_key)}"
            ) from e
        
        url = f"{base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": temperature,
        }

        try:
            client = self._get_client()
            response = await client.post(url, json=payload, headers=headers)
        except Exception as e:
            if not self._should_retry_with_new_client(e):
                raise
            logger.warning(f"检测到AI客户端状态异常，重建客户端后重试: {e}")
            await self._reset_current_loop_client()
            client = self._get_client()
            response = await client.post(url, json=payload, headers=headers)

        if response.status_code != 200:
            logger.error(f"AI API返回错误: {response.status_code}, body: {response.text[:500]}")

        response.raise_for_status()

        # 解析响应
        try:
            data = response.json()
        except Exception as e:
            logger.error(f"JSON解析失败，原始响应: {response.text[:500]}")
            raise RuntimeError(f"AI响应格式错误: {e}")

        # 提取content
        try:
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError(f"AI返回空内容: finish_reason={data['choices'][0].get('finish_reason')}, body={str(data)[:500]}")
            return content
        except (KeyError, IndexError) as e:
            logger.error(f"无法提取content，响应数据: {data}")
            raise RuntimeError(f"AI响应结构异常: {e}")


# 全局单例
_ai_client: Optional[AIClient] = None


def get_ai_client() -> AIClient:
    """获取全局AI客户端单例"""
    global _ai_client
    if _ai_client is None:
        _ai_client = AIClient()
    return _ai_client
