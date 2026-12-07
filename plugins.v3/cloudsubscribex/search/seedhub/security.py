"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.seedhub.security import (
    threading,
    time,
    Any,
    Callable,
    Dict,
    Optional,
    urlparse,
    browser_proxy,
    get_cloudflare_solver,
    is_cloudflare_challenge,
    playwright_snapshot,
    RequestGate,
    gated_request,
    requests,
    logger,
    SeedHubSecurity,
)

__all__ = [
    "threading",
    "time",
    "Any",
    "Callable",
    "Dict",
    "Optional",
    "urlparse",
    "browser_proxy",
    "get_cloudflare_solver",
    "is_cloudflare_challenge",
    "playwright_snapshot",
    "RequestGate",
    "gated_request",
    "requests",
    "logger",
    "SeedHubSecurity",
]
