from threading import Lock
from time import monotonic, sleep
from typing import Dict, List, Any, Optional
from urllib.parse import quote, unquote, urlsplit, urlunsplit

IOS_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5_1 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 115wangpan_ios/36.2.20"
)


def get_ios_ua_app(app: bool = True) -> Dict[str, str]:
    """
    获取 IOS 设备的 header（UA）和 APP

    :param app (bool): 是否添加 app 参数，默认为 True

    :return Dict: 包含 headers 和可选 app 参数的字典
    """
    kwargs: Dict[str, Any] = {
        "headers": {"user-agent": IOS_UA},
    }
    if app:
        kwargs["app"] = "ios"
    return kwargs


class RateLimiter:
    """
    速率限制器，基于滑动时间窗口的流控工具类
    """

    def __init__(self, max_calls: int = 2, time_window: float = 1.0, name: str = ""):
        """
        初始化速率限制器

        :param max_calls: 时间窗口内最大调用次数，默认2次
        :param time_window: 时间窗口大小（秒），默认1.0秒
        :param name: 限流器名称，用于日志输出，默认为空
        """
        self.max_calls = max_calls
        self.time_window = time_window
        self.name = name
        self._lock = Lock()
        self._call_times: List[float] = []

    def acquire(self):
        """
        获取调用许可，如果超过限制会阻塞等待直到满足条件
        """
        with self._lock:
            now = monotonic()
            self._call_times = [
                t for t in self._call_times if now - t < self.time_window
            ]

            if len(self._call_times) >= self.max_calls:
                oldest_call = min(self._call_times)
                wait_time = self.time_window - (now - oldest_call)
                if wait_time > 0:
                    sleep(wait_time)
                    now = monotonic()
                    self._call_times = [
                        t for t in self._call_times if now - t < self.time_window
                    ]
            self._call_times.append(now)


_PROXY_SCHEMES = frozenset({"http", "https", "socks4", "socks5", "socks5h"})


def normalize_proxy_address(proxy: Any) -> str:
    """规范化代理地址：缺 scheme 时补 http://，非法时返回空串。

    与 CloudSubscribeX 的 utils/http_client.normalize_proxy_address 同款
    逻辑（本插件不跨插件 import，故在此复刻一份）。
    """
    value = str(proxy or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        value = f"http:{value}"
    elif "://" not in value:
        value = f"http://{value}"
    try:
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in _PROXY_SCHEMES or not parsed.hostname:
            return ""
        host = parsed.hostname
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        userinfo = ""
        if parsed.username is not None:
            userinfo = quote(unquote(parsed.username), safe="")
            if parsed.password is not None:
                userinfo += f":{quote(unquote(parsed.password), safe='')}"
            userinfo += "@"
        netloc = f"{userinfo}{host}"
        if parsed.port is not None:
            netloc += f":{parsed.port}"
        return urlunsplit((parsed.scheme.lower(), netloc, parsed.path, parsed.query, parsed.fragment))
    except (TypeError, ValueError):
        return ""


def validate_proxy_address(proxy: Any) -> str:
    """校验代理地址并返回规范化结果；为空返回空串，非法抛 ValueError。"""
    raw_value = str(proxy or "").strip()
    if not raw_value:
        return ""
    value = normalize_proxy_address(raw_value)
    if not value:
        raise ValueError("代理地址无效，仅支持 http、https、socks4、socks5 或 socks5h")
    parsed = urlsplit(value)
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("代理地址不能包含路径、查询参数或 fragment")
    return urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))


def proxy_server(proxy: Any) -> str:
    """取代理的 scheme://host:port 部分（去掉鉴权信息）。"""
    value = normalize_proxy_address(proxy)
    if not value:
        return ""
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    server = f"{parsed.scheme}://{host}"
    if parsed.port is not None:
        server += f":{parsed.port}"
    return server


def build_proxy_url(proxy: Any, username: Any = "", password: Any = "") -> str:
    """把代理地址与鉴权信息拼成一个带 userinfo 的代理 URL；为空返回空串。"""
    value = validate_proxy_address(proxy)
    normalized_username = str(username or "").strip()
    normalized_password = str(password or "").strip()
    if not value:
        if normalized_username or normalized_password:
            raise ValueError("填写代理鉴权信息前必须先填写代理地址")
        return ""
    if normalized_password and not normalized_username:
        raise ValueError("填写代理密码时必须同时填写代理用户名")
    if not normalized_username:
        return value
    parsed = urlsplit(value)
    userinfo = quote(normalized_username, safe="")
    if normalized_password:
        userinfo += f":{quote(normalized_password, safe='')}"
    return urlunsplit((parsed.scheme, f"{userinfo}@{urlsplit(proxy_server(value)).netloc}", "", "", ""))


def normalize_proxies(proxy: Any) -> Optional[Dict[str, str]]:
    """把代理配置转成 requests/oss2 用的 proxies 字典；无代理返回 None。"""
    if not proxy:
        return None
    if isinstance(proxy, str):
        value = normalize_proxy_address(proxy)
        return {"http": value, "https": value} if value else None
    if isinstance(proxy, dict):
        if proxy.get("server"):
            value = build_proxy_url(proxy.get("server"), proxy.get("username"), proxy.get("password"))
            return {"http": value, "https": value} if value else None
        normalized = {str(key): normalize_proxy_address(value) for key, value in proxy.items() if
                      normalize_proxy_address(value)}
        return normalized or None
    return None
