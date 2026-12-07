"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.pinglian.resource import (
    annotations,
    threading,
    time,
    Any,
    Dict,
    Optional,
    logger,
    PinglianClient,
    PinglianError,
    append_share_password,
    normalize_resource_type,
    resource_type_from_url,
    create_platform_ttl_cache,
    normalize_platform_cache_key,
    PinglianResourceService,
)

__all__ = [
    "annotations",
    "threading",
    "time",
    "Any",
    "Dict",
    "Optional",
    "logger",
    "PinglianClient",
    "PinglianError",
    "append_share_password",
    "normalize_resource_type",
    "resource_type_from_url",
    "create_platform_ttl_cache",
    "normalize_platform_cache_key",
    "PinglianResourceService",
]
