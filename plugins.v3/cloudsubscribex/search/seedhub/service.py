"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.seedhub.service import (
    re,
    ThreadPoolExecutor,
    Any,
    Dict,
    Iterable,
    List,
    Optional,
    MediaType,
    SeedHubClient,
    SeedHubError,
    clear_cache,
    media_titles,
    normalize_magnets,
    parse_size_str,
    extract_season,
    extract_year,
    title_matches,
    unique_texts,
    resource_type_from_url,
    SearchQuery,
    SeedHubSearchService,
)

__all__ = [
    "re",
    "ThreadPoolExecutor",
    "Any",
    "Dict",
    "Iterable",
    "List",
    "Optional",
    "MediaType",
    "SeedHubClient",
    "SeedHubError",
    "clear_cache",
    "media_titles",
    "normalize_magnets",
    "parse_size_str",
    "extract_season",
    "extract_year",
    "title_matches",
    "unique_texts",
    "resource_type_from_url",
    "SearchQuery",
    "SeedHubSearchService",
]
