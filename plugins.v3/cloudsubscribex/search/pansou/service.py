"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.pansou.service import (
    re,
    Any,
    Dict,
    List,
    unicodedata,
    logger,
    MediaInfo,
    MediaType,
    clear_cache,
    normalize_magnets,
    normalize_season,
    configured_resource_types,
    normalize_resource_type,
    resource_type_name,
    SearchQuery,
    PanSouSearchService,
)

__all__ = [
    "re",
    "Any",
    "Dict",
    "List",
    "unicodedata",
    "logger",
    "MediaInfo",
    "MediaType",
    "clear_cache",
    "normalize_magnets",
    "normalize_season",
    "configured_resource_types",
    "normalize_resource_type",
    "resource_type_name",
    "SearchQuery",
    "PanSouSearchService",
]
