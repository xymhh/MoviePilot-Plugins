"""盘搜（PanSou）HTTP 客户端。

从 CSX ``search_core/pansou/client.py`` 移植并精简：只保留搜索、健康
检查、登录 token 缓存、JSON 清洗；不依赖 CSX / app.* 模块，只用标准库
与 requests。搜索接口按 PanSou 服务约定使用 ``POST /api/search`` +
JSON body；若服务端只支持旧式 GET，则自动回退为 query 参数调用。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

import requests

try:
    from app.sdk.logging import logger
except ImportError:
    try:
        from app.log import logger
    except ImportError:
        logger = logging.getLogger(__name__)

__all__ = ["PanSouClient"]

SESSION_DATA_KEY = "pansou_auth_session"


def _normalize_proxies(proxy: Any) -> Optional[Dict[str, str]]:
    """把用户配置的代理字符串转成 requests 的 proxies 字典。"""
    if not proxy:
        return None
    if isinstance(proxy, dict):
        return {str(k): str(v) for k, v in proxy.items() if v}
    text = str(proxy).strip()
    if not text:
        return None
    if "://" not in text:
        text = "http://" + text
    return {"http": text, "https": text}


class PanSouClient:
    """PanSou 网盘搜索客户端（带登录 token 缓存与健康检查）。"""

    MAX_RAW_RESULTS = 100

    @staticmethod
    def _sanitize_json_strings(value: Any) -> Any:
        """清洗非法 UTF-8 surrogate，避免 JSON 序列化时炸掉。"""
        if isinstance(value, str):
            return value.encode("utf-8", errors="replace").decode("utf-8")
        if isinstance(value, list):
            return [PanSouClient._sanitize_json_strings(item) for item in value]
        if isinstance(value, dict):
            return {
                PanSouClient._sanitize_json_strings(k):
                    PanSouClient._sanitize_json_strings(v)
                for k, v in value.items()
            }
        return value

    @classmethod
    def _response_json(cls, response: Any) -> Dict[str, Any]:
        """兼容个别结果中的非法 UTF-8 surrogate，并保证返回 dict。"""
        try:
            payload = response.json()
        except (UnicodeError, ValueError):
            raw = getattr(response, "content", b"")
            if isinstance(raw, bytes):
                text = raw.decode("utf-8", errors="replace")
            else:
                text = str(raw).encode("utf-8", errors="replace").decode("utf-8")
            payload = json.loads(text)
        payload = cls._sanitize_json_strings(payload)
        if not isinstance(payload, dict):
            raise ValueError("响应不是 JSON 对象")
        return payload

    def __init__(
        self,
        base_url: str,
        username: str = "",
        password: str = "",
        auth_enabled: bool = True,
        proxy: Any = None,
        search_timeout: int = 60,
        get_data_func: Optional[Callable[[str], Any]] = None,
        save_data_func: Optional[Callable[[str, Any], None]] = None,
        request_fn: Optional[Callable[..., Any]] = None,
    ):
        self.base_url = (base_url or "").strip().rstrip("/")
        self.username = str(username or "")
        self.password = str(password or "")
        self.auth_enabled = bool(auth_enabled)
        self.search_timeout = max(5, min(int(search_timeout or 60), 120))
        self._proxies = _normalize_proxies(proxy)
        self._get_data_func = get_data_func
        self._save_data_func = save_data_func
        self._session = requests.Session()
        self._session.trust_env = False
        self._request_fn = request_fn or self._session.request
        self._token: Optional[str] = None
        self._token_expires: Optional[datetime] = None
        self._auth_lock = threading.RLock()
        self._login_lock = threading.RLock()
        self._restore_token()

    def close(self) -> None:
        """释放会话资源。"""
        try:
            self._session.close()
        except Exception as error:  # noqa: BLE001
            logger.debug(f"关闭 PanSou 会话失败：{error}")

    # -- token 持久化 --

    def _restore_token(self) -> None:
        if not self.auth_enabled or not self._get_data_func:
            return
        try:
            data = self._get_data_func(SESSION_DATA_KEY) or {}
            if not isinstance(data, dict):
                return
            if str(data.get("base_url") or "").rstrip("/") != self.base_url:
                return
            if str(data.get("username") or "") != self.username:
                return
            token = str(data.get("token") or "").strip()
            expires_at = float(data.get("expires_at") or 0)
            if token and expires_at > time.time() + 300:
                self._token = token
                self._token_expires = datetime.fromtimestamp(expires_at)
        except Exception as error:  # noqa: BLE001 - 持久化失败不能阻断搜索
            logger.debug(f"PanSou 恢复登录状态失败：{error}")

    def _save_token(self) -> None:
        if not self._save_data_func:
            return
        try:
            value = {}
            if self._token and self._token_expires:
                value = {
                    "base_url": self.base_url,
                    "username": self.username,
                    "token": self._token,
                    "expires_at": self._token_expires.timestamp(),
                }
            self._save_data_func(SESSION_DATA_KEY, value)
        except Exception as error:  # noqa: BLE001
            logger.debug(f"PanSou 保存登录状态失败：{error}")

    def _clear_token(self) -> None:
        self._token = None
        self._token_expires = None
        self._save_token()

    def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        return self._request_fn(method, url, **kwargs)

    def _get_token(self) -> Optional[str]:
        with self._auth_lock:
            now = datetime.now()
            if self._token and self._token_expires and now < self._token_expires - timedelta(minutes=5):
                return self._token
            with self._login_lock:
                self._restore_token()
                now = datetime.now()
                if self._token and self._token_expires and now < self._token_expires - timedelta(minutes=5):
                    return self._token
                if not self.base_url or not self.username or not self.password:
                    logger.error("PanSou 认证已启用但未配置地址或用户名密码")
                    return None
                try:
                    response = self._request(
                        "POST",
                        f"{self.base_url}/api/auth/login",
                        json={"username": self.username, "password": self.password},
                        timeout=min(10, self.search_timeout),
                        proxies=self._proxies,
                    )
                    if response.status_code != 200:
                        logger.error(f"PanSou 登录失败: HTTP {response.status_code}")
                        return None
                    data = self._response_json(response)
                    self._token = str(data.get("token") or "").strip() or None
                    expires_at = data.get("expires_at")
                    self._token_expires = (
                        datetime.fromtimestamp(float(expires_at))
                        if expires_at else datetime.now() + timedelta(hours=24)
                    )
                    self._save_token()
                    logger.debug("PanSou Token 获取成功")
                    return self._token
                except Exception as error:  # noqa: BLE001
                    logger.error(f"PanSou 登录失败：{error}")
                    return None

    # -- 健康检查 --

    def health(self, timeout: int = 5) -> Dict[str, Any]:
        """读取 PanSou 健康信息，用于 UI 连接状态展示。"""
        if not self.base_url:
            return {"status": "error", "error": "未配置 PanSou 服务地址"}
        try:
            response = self._request(
                "GET",
                f"{self.base_url}/api/health",
                timeout=max(2, min(int(timeout or 5), 10)),
                proxies=self._proxies,
            )
            if response.status_code != 200:
                return {
                    "status": "error",
                    "error": f"健康检查失败: HTTP {response.status_code}",
                }
            payload = self._response_json(response)
            for key in ("plugins", "channels"):
                values = payload.get(key) or []
                payload[key] = list(dict.fromkeys(
                    str(v).strip() for v in values if str(v or "").strip()
                ))
            return payload
        except (requests.exceptions.RequestException, ValueError) as error:
            return {"status": "error", "error": f"健康检查失败: {type(error).__name__}"}
        except Exception as error:  # noqa: BLE001
            return {"status": "error", "error": f"健康检查失败: {error}"}

    # -- 搜索 --

    def request_search(
        self,
        keyword: str,
        cloud_types: Optional[List[str]] = None,
        channels: Optional[List[str]] = None,
        plugins: Optional[List[str]] = None,
        filter_config: Optional[Dict[str, List[str]]] = None,
        refresh: bool = False,
        concurrency: Optional[int] = None,
        response_mode: str = "results",
    ) -> Dict[str, Any]:
        """调用 PanSou /api/search 并返回原始结果列表。"""
        keyword = str(keyword or "").strip()
        if not keyword:
            return {"error": "搜索关键词不能为空", "keyword": keyword}
        if not self.base_url:
            return {"error": "未配置 PanSou 服务地址", "keyword": keyword}

        payload: Dict[str, Any] = {
            "kw": keyword,
            "refresh": bool(refresh),
            "res": "merge" if response_mode == "merge" else "results",
            "src": "all",
        }
        if concurrency:
            try:
                payload["conc"] = min(max(int(concurrency), 1), 100)
            except (TypeError, ValueError):
                pass
        for key, values in (
            ("channels", channels),
            ("plugins", plugins),
            ("cloud_types", cloud_types),
        ):
            if values:
                payload[key] = [str(v).strip() for v in values if str(v or "").strip()]
        normalized_filter = {
            key: [str(v).strip() for v in (filter_config or {}).get(key, []) if str(v or "").strip()]
            for key in ("include", "exclude")
        }
        normalized_filter = {k: v for k, v in normalized_filter.items() if v}
        if normalized_filter:
            payload["filter"] = normalized_filter

        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.auth_enabled:
            token = self._get_token()
            if not token:
                return {
                    "error": "PanSou 认证失败，请检查用户名和密码",
                    "keyword": keyword,
                }
            headers["Authorization"] = f"Bearer {token}"

        url = f"{self.base_url}/api/search"
        started = time.monotonic()
        try:
            response = self._request(
                "POST", url, json=payload, headers=headers,
                timeout=self.search_timeout, proxies=self._proxies,
            )
            # 旧版服务端只支持 GET：自动回退
            if response.status_code in (404, 405):
                response = self._request(
                    "GET", url, params=payload, headers=headers,
                    timeout=self.search_timeout, proxies=self._proxies,
                )
            # token 失效：清掉重登后重试一次
            if response.status_code == 401 and self.auth_enabled:
                self._clear_token()
                token = self._get_token()
                if not token:
                    return {"error": "PanSou 认证失败，请检查用户名和密码", "keyword": keyword}
                headers["Authorization"] = f"Bearer {token}"
                response = self._request(
                    "POST", url, json=payload, headers=headers,
                    timeout=self.search_timeout, proxies=self._proxies,
                )
            if response.status_code != 200:
                return {
                    "error": f"搜索请求失败: HTTP {response.status_code}",
                    "keyword": keyword,
                }
            data = self._response_json(response)
            if data.get("code") not in (0, None):
                return {
                    "error": str(data.get("message") or "搜索失败"),
                    "keyword": keyword,
                }
            body = data.get("data") or {}
            if not isinstance(body, dict):
                body = {}
            results = body.get("results")
            if not isinstance(results, list):
                results = []
            # merge 模式按网盘类型轮询展开，避免单一类型占满上限
            merged = body.get("merged_by_type")
            if response_mode == "merge" and isinstance(merged, dict):
                typed = {
                    str(k): [item for item in v if isinstance(item, dict)]
                    for k, v in merged.items() if isinstance(v, list)
                }
                results = []
                while typed and len(results) < self.MAX_RAW_RESULTS:
                    for kind in list(typed):
                        values = typed[kind]
                        if not values:
                            typed.pop(kind, None)
                            continue
                        item = values.pop(0)
                        results.append({
                            "title": str(item.get("note") or "").strip(),
                            "datetime": item.get("datetime") or "",
                            "source": item.get("source") or "",
                            "links": [{
                                "url": item.get("url") or "",
                                "password": item.get("password") or "",
                                "work_title": item.get("note") or "",
                                "description": item.get("note") or "",
                                "type": kind,
                            }],
                        })
            raw_count = len(results)
            results = results[:self.MAX_RAW_RESULTS]
            return {
                "keyword": keyword,
                "total": body.get("total", len(results)),
                "raw_count": raw_count,
                "processed_count": len(results),
                "elapsed_ms": int((time.monotonic() - started) * 1000),
                "results": results,
                "merged_by_type": merged if isinstance(merged, dict) else {},
            }
        except requests.exceptions.Timeout:
            return {"error": "搜索请求超时，请稍后重试", "keyword": keyword}
        except requests.exceptions.RequestException as error:
            return {"error": f"搜索请求失败：{type(error).__name__}", "keyword": keyword}
        except Exception as error:  # noqa: BLE001
            logger.error(f"PanSou 搜索失败：{error}")
            return {"error": f"搜索失败：{error}", "keyword": keyword}
