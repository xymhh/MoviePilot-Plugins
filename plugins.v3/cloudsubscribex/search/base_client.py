"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ..search_core.base_client import (
    annotations,
    threading,
    Optional,
    RequestGate,
    normalize_proxy_address,
    create_platform_ttl_cache,
    BaseSearchClient,
)

__all__ = [
    "annotations",
    "threading",
    "Optional",
    "RequestGate",
    "normalize_proxy_address",
    "create_platform_ttl_cache",
    "BaseSearchClient",
]
