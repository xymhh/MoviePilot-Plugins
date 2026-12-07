"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ..search_core.platform_rules import (
    hashlib,
    json,
    Any,
    Dict,
    List,
    Optional,
    logger,
    MediaInfo,
    TorrentInfo,
    StringUtils,
    OwnerDelegator,
    positive_ints,
    PlatformRuleService,
)

__all__ = [
    "hashlib",
    "json",
    "Any",
    "Dict",
    "List",
    "Optional",
    "logger",
    "MediaInfo",
    "TorrentInfo",
    "StringUtils",
    "OwnerDelegator",
    "positive_ints",
    "PlatformRuleService",
]
