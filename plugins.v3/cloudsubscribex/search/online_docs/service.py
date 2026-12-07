"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.online_docs.service import (
    re,
    Any,
    Dict,
    Iterable,
    List,
    logger,
    OnlineDocumentClient,
    is_online_document_url,
    clear_cache,
    SUPPORTED_RESOURCE_TYPES,
    normalize_resource_type,
    SearchQuery,
    format_search_log_prefix,
    OnlineDocumentSearchService,
)

__all__ = [
    "re",
    "Any",
    "Dict",
    "Iterable",
    "List",
    "logger",
    "OnlineDocumentClient",
    "is_online_document_url",
    "clear_cache",
    "SUPPORTED_RESOURCE_TYPES",
    "normalize_resource_type",
    "SearchQuery",
    "format_search_log_prefix",
    "OnlineDocumentSearchService",
]
