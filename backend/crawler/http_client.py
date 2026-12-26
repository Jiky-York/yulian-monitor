"""
纯 HTTP 采集基础层（不依赖任何浏览器）。

只做三件事：带超时的请求、有限重试、礼貌间隔。所有平台解析逻辑放在
http_sources.py / official_sources.py，方便单独替换或接入自定义接口。
"""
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

    def __init__(self, timeout: float = 12.0, sleep_scale: float = 0.45, retries: int = 1):
        self.timeout = max(1.0, float(timeout or 12.0))
        self.sleep_scale = max(0.0, float(sleep_scale or 0.0))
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
        except ValueError as exc:
            # 部分平台返回 JSONP / 带 BOM 的 JSON，这里做一次容错
            text = resp.text.strip().lstrip("\ufeff")
            try:
                import json
                return json.loads(text), None
            except Exception:
                return None, f"响应不是 JSON（前 80 字符）: {text[:80]!r}"

    def get_text(self, url: str, params: Optional[Dict[str, Any]] = None,
                 headers: Optional[Dict[str, str]] = None
                 ) -> Tuple[Optional[str], Optional[str]]:
        resp, err = self._request(url, params, headers)
        if err:
            return None, err
        assert resp is not None
        if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
            resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text, None

    def close(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass
