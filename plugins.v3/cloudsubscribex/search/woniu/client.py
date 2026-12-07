"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.woniu.client import (
    annotations,
    re,
    threading,
    time,
    Any,
    Callable,
    Dict,
    List,
    Optional,
    quote,
    logger,
    BeautifulSoup,
    RequestGate,
    gated_idempotent_request,
    gated_request,
    normalize_proxies,
    request_error_summary,
    requests,
    WoniuError,
    WoniuClient,
)

__all__ = [
    "annotations",
    "re",
    "threading",
    "time",
    "Any",
    "Callable",
    "Dict",
    "List",
    "Optional",
    "quote",
    "logger",
    "BeautifulSoup",
    "RequestGate",
    "gated_idempotent_request",
    "gated_request",
    "normalize_proxies",
    "request_error_summary",
    "requests",
    "WoniuError",
    "WoniuClient",
]
