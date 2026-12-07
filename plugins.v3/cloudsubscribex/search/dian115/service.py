"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.dian115.service import (
    copy,
    re,
    Any,
    Dict,
    List,
    Mapping,
    Optional,
    urlencode,
    logger,
    MediaType,
    Dian115Client,
    Dian115Error,
    Dian115ResourceService,
    PointBudgetLedger,
    unique_texts,
    OwnerDelegator,
    SearchQuery,
    format_search_label,
    tmdb_id_of,
    create_platform_ttl_cache,
    MediaFileParser,
    Dian115SearchService,
)

__all__ = [
    "copy",
    "re",
    "Any",
    "Dict",
    "List",
    "Mapping",
    "Optional",
    "urlencode",
    "logger",
    "MediaType",
    "Dian115Client",
    "Dian115Error",
    "Dian115ResourceService",
    "PointBudgetLedger",
    "unique_texts",
    "OwnerDelegator",
    "SearchQuery",
    "format_search_label",
    "tmdb_id_of",
    "create_platform_ttl_cache",
    "MediaFileParser",
    "Dian115SearchService",
]
