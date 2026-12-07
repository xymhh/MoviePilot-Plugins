"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.pianku.service import (
    Any,
    Iterable,
    PiankuClient,
    PiankuResourceService,
    clear_cache,
    SearchQuery,
    logger,
    PiankuSearchService,
)

__all__ = [
    "Any",
    "Iterable",
    "PiankuClient",
    "PiankuResourceService",
    "clear_cache",
    "SearchQuery",
    "logger",
    "PiankuSearchService",
]
