"""兼容转接：实现已在 P2 第 0 步搬到 domain/matching.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.matching import。
"""

from ..domain.matching import (
    extract_mikan_rss_params,
    extract_resource_tags,
    extract_season,
    extract_year,
    is_anime_media,
    media_aliases,
    media_identifier_queries,
    normalize_season,
    normalize_title,
    positive_ints,
    resource_title_matches,
    search_keyword_candidates,
    title_matches,
    title_without_season,
    unique_texts,
)

__all__ = [
    "extract_mikan_rss_params",
    "extract_resource_tags",
    "extract_season",
    "extract_year",
    "is_anime_media",
    "media_aliases",
    "media_identifier_queries",
    "normalize_season",
    "normalize_title",
    "positive_ints",
    "resource_title_matches",
    "search_keyword_candidates",
    "title_matches",
    "title_without_season",
    "unique_texts",
]
