"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.pansou.client import (
    json,
    threading,
    time,
    datetime,
    timedelta,
    Any,
    Callable,
    Dict,
    List,
    Optional,
    logger,
    RequestGate,
    gated_request,
    normalize_proxies,
    requests,
    PANSOU_API_TYPES,
    to_pansou_api_type,
    PanSouClient,
)

__all__ = [
    "json",
    "threading",
    "time",
    "datetime",
    "timedelta",
    "Any",
    "Callable",
    "Dict",
    "List",
    "Optional",
    "logger",
    "RequestGate",
    "gated_request",
    "normalize_proxies",
    "requests",
    "PANSOU_API_TYPES",
    "to_pansou_api_type",
    "PanSouClient",
]
