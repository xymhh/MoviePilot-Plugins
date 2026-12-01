# transport.py —— OSS 数据面连接池与代理（移植自 P115DiskX p115_api._oss_http_pool 与 tools.py 代理函数）。
from __future__ import annotations

import logging
import threading
from typing import Any, Dict, Optional
from urllib.parse import quote, unquote, urlsplit, urlunsplit

logger = logging.getLogger(__name__)

#: 共享连接池参数：与 P115DiskX 一致，整次上传的所有分片共用一个池。
POOL_NUM_POOLS = 16
POOL_MAXSIZE = 64

#: 代理仅支持的 scheme。
_PROXY_SCHEMES = frozenset({"http", "https", "socks4", "socks5", "socks5h"})

_pool_cache: Dict[str, Any] = {}
_pool_cache_lock = threading.Lock()


def normalize_proxy_address(proxy: Any) -> str:
    """规范化代理地址：缺 scheme 时补 http://，非法时返回空串。"""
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
        return urlunsplit(
            (parsed.scheme.lower(), netloc, parsed.path, parsed.query, parsed.fragment)
        )
    except (TypeError, ValueError):
        return ""


def validate_proxy_address(proxy: Any) -> str:
    """校验代理地址并返回规范化结果；为空返回空串，非法抛 ValueError。

    代理地址只接受 scheme://host:port，不允许带路径、查询串或 fragment。
    """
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


def build_proxy_url(proxy: Any, username: Any = None, password: Any = None) -> str:
    """把代理地址与鉴权信息拼成一个带 userinfo 的代理 URL；为空返回空串。

    只接受 http/https/socks4/socks5/socks5h，禁路径/查询串；只填密码
    不填用户名时抛 ValueError；无代理地址却填了鉴权信息时抛 ValueError。
    """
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
    return urlunsplit(
        (parsed.scheme, f"{userinfo}@{urlsplit(proxy_server(value)).netloc}", "", "", "")
    )


def normalize_proxies(proxy: Any) -> Optional[Dict[str, str]]:
    """把代理配置转成 requests/oss2/p115oss 用的 proxies 字典；无代理返回 None。

    接受单个代理 URL 字符串，或 {"server": ..., "username": ..., "password": ...}
    形式的 dict。只走 OSS 数据面，115 API 直连，不经过这里。
    """
    if not proxy:
        return None
    if isinstance(proxy, str):
        value = normalize_proxy_address(proxy)
        return {"http": value, "https": value} if value else None
    if isinstance(proxy, dict):
        if proxy.get("server"):
            value = build_proxy_url(
                proxy.get("server"), proxy.get("username"), proxy.get("password")
            )
            return {"http": value, "https": value} if value else None
        normalized = {
            str(key): normalize_proxy_address(value)
            for key, value in proxy.items()
            if normalize_proxy_address(value)
        }
        return normalized or None
    return None


def get_http_pool(proxy_url: Any = None) -> Any:
    """取 OSS 数据面共享连接池：按代理与否缓存一个 PoolManager/ProxyManager。

    有代理时返回 ProxyManager（只走 OSS 数据面），无代理时返回 PoolManager；
    115 API 调用不经过这个池子（直连）。拿不到连接池时返回 None，调用方
    回落到库默认连接。
    """
    proxies = normalize_proxies(proxy_url)
    url = ""
    if proxies:
        url = str(proxies.get("https") or proxies.get("http") or "").strip()
    key = url or "__direct__"
    with _pool_cache_lock:
        if key in _pool_cache:
            return _pool_cache[key]
    try:
        from urllib3_future import PoolManager, ProxyManager
    except ImportError:
        try:
            from urllib3 import PoolManager, ProxyManager
        except ImportError as e:
            logger.warning(f"urllib3 不可用，OSS 数据面使用默认连接：{e}")
            return None
    try:
        if url:
            pool = ProxyManager(url, num_pools=POOL_NUM_POOLS, maxsize=POOL_MAXSIZE)
            logger.info("OSS 数据面使用代理连接池")
        else:
            pool = PoolManager(num_pools=POOL_NUM_POOLS, maxsize=POOL_MAXSIZE)
    except Exception as e:  # noqa: BLE001 - 建池失败就退回库默认连接
        logger.warning(f"创建 OSS 连接池失败，改用默认连接：{e}")
        return None
    with _pool_cache_lock:
        _pool_cache[key] = pool
    return pool
