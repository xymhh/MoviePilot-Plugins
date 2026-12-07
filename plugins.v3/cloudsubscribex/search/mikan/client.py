"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.mikan.client import (
    re,
    ET,
    Any,
    Dict,
    List,
    Optional,
    parse_qs,
    quote,
    urljoin,
    urlparse,
    BeautifulSoup,
    RequestGate,
    gated_request,
    normalize_proxies,
    request_error_summary,
    requests,
    build_magnet_url,
    parse_size_str,
    extract_fansub_from_title,
    MikanClientError,
    MikanClient,
)

__all__ = [
    "re",
    "ET",
    "Any",
    "Dict",
    "List",
    "Optional",
    "parse_qs",
    "quote",
    "urljoin",
    "urlparse",
    "BeautifulSoup",
    "RequestGate",
    "gated_request",
    "normalize_proxies",
    "request_error_summary",
    "requests",
    "build_magnet_url",
    "parse_size_str",
    "extract_fansub_from_title",
    "MikanClientError",
    "MikanClient",
]
