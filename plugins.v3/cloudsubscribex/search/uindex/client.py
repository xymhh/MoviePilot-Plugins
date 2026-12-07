"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.uindex.client import (
    html,
    re,
    Any,
    Dict,
    List,
    Optional,
    quote,
    unquote,
    logger,
    UIndexSecurity,
    UIndexSecurityError,
    BaseSearchClient,
    gated_idempotent_request,
    normalize_proxies,
    request_error_summary,
    requests,
    _HASH_REGEX,
    _MAGNET_REGEX,
    parse_size_str,
    UIndexError,
    UIndexClient,
)

__all__ = [
    "html",
    "re",
    "Any",
    "Dict",
    "List",
    "Optional",
    "quote",
    "unquote",
    "logger",
    "UIndexSecurity",
    "UIndexSecurityError",
    "BaseSearchClient",
    "gated_idempotent_request",
    "normalize_proxies",
    "request_error_summary",
    "requests",
    "parse_size_str",
    "UIndexError",
    "UIndexClient",
]
