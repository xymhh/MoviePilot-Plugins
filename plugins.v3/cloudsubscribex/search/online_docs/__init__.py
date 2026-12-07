"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.online_docs import (
    OnlineDocumentClient,
    is_online_document_url,
    parse_online_document,
    OnlineDocumentSearchService,
)

__all__ = [
    "OnlineDocumentClient",
    "is_online_document_url",
    "parse_online_document",
    "OnlineDocumentSearchService",
]
