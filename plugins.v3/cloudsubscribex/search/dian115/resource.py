"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.dian115.resource import (
    threading,
    time,
    Any,
    Dict,
    Optional,
    logger,
    Dian115Client,
    Dian115Error,
    resource_path,
    share_path,
    cached_resource_call,
    create_platform_ttl_cache,
    normalize_platform_cache_key,
    Dian115ResourceService,
)

__all__ = [
    "threading",
    "time",
    "Any",
    "Dict",
    "Optional",
    "logger",
    "Dian115Client",
    "Dian115Error",
    "resource_path",
    "share_path",
    "cached_resource_call",
    "create_platform_ttl_cache",
    "normalize_platform_cache_key",
    "Dian115ResourceService",
]
