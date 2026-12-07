"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ....search_core.hdhive.open.client import (
    json,
    secrets,
    threading,
    time,
    urllib,
    Any,
    Callable,
    Dict,
    Optional,
    logger,
    RequestGate,
    gated_request,
    normalize_proxies,
    requests,
    cached_resource_call,
    create_platform_ttl_cache,
    normalize_platform_cache_key,
    HDHiveOpenAPIError,
    HDHiveOpenAPIClient,
)

__all__ = [
    "json",
    "secrets",
    "threading",
    "time",
    "urllib",
    "Any",
    "Callable",
    "Dict",
    "Optional",
    "logger",
    "RequestGate",
    "gated_request",
    "normalize_proxies",
    "requests",
    "cached_resource_call",
    "create_platform_ttl_cache",
    "normalize_platform_cache_key",
    "HDHiveOpenAPIError",
    "HDHiveOpenAPIClient",
]
