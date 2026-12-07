"""兼容转接：实现已在 P2 第 0 步搬到 domain/search.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.search import。
"""

from ..domain.search import (
    SearchCapability,
    SearchPolicy,
    SearchQuery,
    format_search_label,
    format_search_log_prefix,
)

__all__ = [
    "SearchCapability",
    "SearchPolicy",
    "SearchQuery",
    "format_search_label",
    "format_search_log_prefix",
]
