"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.animegarden.client import (
    Any,
    Dict,
    Iterable,
    List,
    Optional,
    urlparse,
    RequestGate,
    gated_request,
    normalize_proxies,
    request_error_summary,
    requests,
    AnimeGardenClientError,
    AnimeGardenClient,
)

__all__ = [
    "Any",
    "Dict",
    "Iterable",
    "List",
    "Optional",
    "urlparse",
    "RequestGate",
    "gated_request",
    "normalize_proxies",
    "request_error_summary",
    "requests",
    "AnimeGardenClientError",
    "AnimeGardenClient",
]
