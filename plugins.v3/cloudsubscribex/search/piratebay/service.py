"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.piratebay.service import (
    Any,
    Dict,
    List,
    Optional,
    MediaType,
    PirateBayClient,
    PirateBayError,
    BaseMagnetSearchService,
    extract_year,
    unique_texts,
    PirateBaySearchService,
)

__all__ = [
    "Any",
    "Dict",
    "List",
    "Optional",
    "MediaType",
    "PirateBayClient",
    "PirateBayError",
    "BaseMagnetSearchService",
    "extract_year",
    "unique_texts",
    "PirateBaySearchService",
]
