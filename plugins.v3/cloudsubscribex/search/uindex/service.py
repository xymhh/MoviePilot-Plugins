"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.uindex.service import (
    Any,
    List,
    Optional,
    logger,
    MediaType,
    UIndexClient,
    UIndexError,
    BaseMagnetSearchService,
    media_titles,
    extract_year,
    unique_texts,
    UIndexSearchService,
)

__all__ = [
    "Any",
    "List",
    "Optional",
    "logger",
    "MediaType",
    "UIndexClient",
    "UIndexError",
    "BaseMagnetSearchService",
    "media_titles",
    "extract_year",
    "unique_texts",
    "UIndexSearchService",
]
