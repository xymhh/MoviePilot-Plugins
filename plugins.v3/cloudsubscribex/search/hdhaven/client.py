"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.hdhaven.client import (
    threading,
    time,
    Any,
    Callable,
    Dict,
    Optional,
    urljoin,
    logger,
    HDHavenTurnstile,
    is_cloudflare_challenge,
    RequestGate,
    RequestGateCancelled,
    RequestGateCooldown,
    gated_idempotent_request,
    normalize_proxies,
    requests,
    HDHavenError,
    HDHavenClient,
)

__all__ = [
    "threading",
    "time",
    "Any",
    "Callable",
    "Dict",
    "Optional",
    "urljoin",
    "logger",
    "HDHavenTurnstile",
    "is_cloudflare_challenge",
    "RequestGate",
    "RequestGateCancelled",
    "RequestGateCooldown",
    "gated_idempotent_request",
    "normalize_proxies",
    "requests",
    "HDHavenError",
    "HDHavenClient",
]
