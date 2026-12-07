"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ..search_core.magnet import (
    re,
    Any,
    Dict,
    Iterable,
    List,
    Optional,
    quote,
    unique_texts,
    parse_magnet_metadata,
    _SIZE_REGEX,
    _MAGNET_REGEX,
    _HASH_REGEX,
    SIZE_UNITS,
    parse_size_str,
    extract_magnet_hash,
    build_magnet_url,
    clear_cache,
    media_titles,
    normalize_magnets,
)

__all__ = [
    "re",
    "Any",
    "Dict",
    "Iterable",
    "List",
    "Optional",
    "quote",
    "unique_texts",
    "parse_magnet_metadata",
    "SIZE_UNITS",
    "parse_size_str",
    "extract_magnet_hash",
    "build_magnet_url",
    "clear_cache",
    "media_titles",
    "normalize_magnets",
]
