"""
纯 HTTP 采集基础层（不依赖任何浏览器）。

只做三件事：带超时的请求、有限重试、礼貌间隔。所有平台解析逻辑放在
http_sources.py / official_sources.py，方便单独替换或接入自定义接口。
"""
import json
import logging
import time
from typing import Any, Dict, Optional, Tuple

import requests

logger = logging.getLogger("MonitoringCrawler")

DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


class HttpFetcher:
    """轻量级 HTTP 客户端：失败返回原因，不抛异常，便于采集链路降级。"""

    def __init__(self, timeout: float = 12.0, sleep_scale: float = 0.45, retries: int = 1,
                 max_depth: int = 12, max_items: int = 200):
        self.timeout = max(1.0, float(timeout or 12.0))
        self.sleep_scale = max(0.0, float(sleep_scale or 0.0))
        # 解析侧上限：由 http_sources 读取，便于按部署规模放开嵌套扫描深度/列表遍历条数
        self.max_depth = max(1, int(max_depth or 12))
        self.max_items = max(1, int(max_items or 200))
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        adapter = requests.adapters.HTTPAdapter(max_retries=max(0, int(retries)))
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def pause(self) -> None:
        """礼貌间隔：避免短时间高频请求同一平台。"""
        if self.sleep_scale > 0:
            time.sleep(0.2 * self.sleep_scale)

    def _request(self, url: str, params: Optional[Dict[str, Any]] = None,
                 headers: Optional[Dict[str, str]] = None
                 ) -> Tuple[Optional[requests.Response], Optional[str]]:
        try:
            resp = self.session.get(url, params=params, headers=headers, timeout=self.timeout)
            self.pause()
            if resp.status_code != 200:
                return None, f"HTTP {resp.status_code} @ {resp.url}"
            return resp, None
        except requests.RequestException as exc:
            return None, f"{type(exc).__name__}: {exc}"
        except Exception as exc:  # 平台返回异常编码/解码错误也不能打断监控
            return None, f"{type(exc).__name__}: {exc}"

    def get_json(self, url: str, params: Optional[Dict[str, Any]] = None,
                 headers: Optional[Dict[str, str]] = None
                 ) -> Tuple[Optional[Any], Optional[str]]:
        resp, err = self._request(url, params, headers)
        if err:
            return None, err
        assert resp is not None
        try:
            return resp.json(), None
        except ValueError:
            # 部分平台返回 JSONP / 带 BOM 的 JSON，这里做一次容错
            text = resp.text.strip().lstrip("\ufeff")
            try:
                return json.loads(text), None
            except Exception:
                return None, f"响应不是 JSON（前 80 字符）: {text[:80]!r}"

    def _text(self, resp: requests.Response) -> str:
        """按页面真实编码取文本，避免 requests 默认 ISO-8859-1 造成中文乱码。"""
        if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
            resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text or ""

    def get_content(self, url: str, params: Optional[Dict[str, Any]] = None,
                    headers: Optional[Dict[str, str]] = None
                    ) -> Tuple[Optional[Any], Optional[str], Optional[str]]:
        """一次请求同时给出 JSON 与文本视图，返回 (payload, text, error)。

        HTML 页面 / 空 body / 非标准 JSON 都不再直接丢弃：payload 为 None 时
        仍可交给 http_sources 的内嵌 JSON、卡片与 RSS/Atom 兜底解析器处理。
        """
        resp, err = self._request(url, params, headers)
        if err:
            return None, None, err
        assert resp is not None
        text = self._text(resp)
        payload: Optional[Any] = None
        try:
            payload = resp.json()
        except ValueError:
            stripped = text.strip().lstrip("\ufeff")
            if stripped:
                try:
                    payload = json.loads(stripped)
                except (ValueError, TypeError):
                    pass
        if not text:
            return payload, None, "响应内容为空"
        return payload, text, None

    def get_text(self, url: str, params: Optional[Dict[str, Any]] = None,
                 headers: Optional[Dict[str, str]] = None
                 ) -> Tuple[Optional[str], Optional[str]]:
        resp, err = self._request(url, params, headers)
        if err:
            return None, err
        assert resp is not None
        return self._text(resp), None

    def close(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass
