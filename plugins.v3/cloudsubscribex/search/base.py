"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ..search_core.base import (
    Any,
    Dict,
    Iterable,
    List,
    Optional,
    MediaType,
    clear_cache,
    media_titles,
    normalize_magnets,
    extract_season,
    extract_year,
    resource_title_matches,
    SearchQuery,
    BaseMagnetSearchService,
    DelegatingSearchService,
)

__all__ = [
    "Any",
    "Dict",
    "Iterable",
    "List",
    "Optional",
    "MediaType",
    "clear_cache",
    "media_titles",
    "normalize_magnets",
    "extract_season",
    "extract_year",
    "resource_title_matches",
    "SearchQuery",
    "BaseMagnetSearchService",
    "DelegatingSearchService",
]
