"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.animegarden.service import (
    json,
    Any,
    Dict,
    List,
    Optional,
    logger,
    AnimeGardenClient,
    AnimeGardenClientError,
    media_titles,
    normalize_magnets,
    unique_texts,
    build_anime_candidate,
    extract_fansub_from_title,
    filter_fansubs,
    release_matches,
    SearchQuery,
    create_platform_ttl_cache,
    AnimeGardenSearchService,
)

__all__ = [
    "json",
    "Any",
    "Dict",
    "List",
    "Optional",
    "logger",
    "AnimeGardenClient",
    "AnimeGardenClientError",
    "media_titles",
    "normalize_magnets",
    "unique_texts",
    "build_anime_candidate",
    "extract_fansub_from_title",
    "filter_fansubs",
    "release_matches",
    "SearchQuery",
    "create_platform_ttl_cache",
    "AnimeGardenSearchService",
]
