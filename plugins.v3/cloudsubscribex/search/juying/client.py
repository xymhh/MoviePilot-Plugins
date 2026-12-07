"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.juying.client import (
    threading,
    time,
    Any,
    Callable,
    Dict,
    Optional,
    logger,
    RequestGate,
    gated_idempotent_request,
    gated_request,
    normalize_proxies,
    request_error_summary,
    requests,
    JuyingError,
    JuyingClient,
)

__all__ = [
    "threading",
    "time",
    "Any",
    "Callable",
    "Dict",
    "Optional",
    "logger",
    "RequestGate",
    "gated_idempotent_request",
    "gated_request",
    "normalize_proxies",
    "request_error_summary",
    "requests",
    "JuyingError",
    "JuyingClient",
]
