"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ..search_core.provider import (
    Any,
    Mapping,
    Optional,
    SearchCapability,
    SearchPolicy,
    SearchProvider,
    SERVICE_ROLE,
    CLIENT_ROLE,
    BUDGET_ROLE,
    MAGNET_CAPABILITIES,
    RESOLVABLE_MAGNET_CAPABILITIES,
    DELEGATING_CAPABILITIES,
    PIANKU_CAPABILITIES,
    POINTS_CAPABILITIES,
    POINTS_PREVIEW_CAPABILITIES,
    PINGLIAN_CAPABILITIES,
    build_search_provider,
)

__all__ = [
    "Any",
    "Mapping",
    "Optional",
    "SearchCapability",
    "SearchPolicy",
    "SearchProvider",
    "SERVICE_ROLE",
    "CLIENT_ROLE",
    "BUDGET_ROLE",
    "MAGNET_CAPABILITIES",
    "RESOLVABLE_MAGNET_CAPABILITIES",
    "DELEGATING_CAPABILITIES",
    "PIANKU_CAPABILITIES",
    "POINTS_CAPABILITIES",
    "POINTS_PREVIEW_CAPABILITIES",
    "PINGLIAN_CAPABILITIES",
    "build_search_provider",
]
