"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.piratebay.definition import (
    annotations,
    Any,
    Dict,
    List,
    Optional,
    PirateBayClient,
    PirateBaySearchService,
    FieldSpec,
    GroupSpec,
    SearchSourceDefinition,
    SearchPolicy,
    MAGNET_CAPABILITIES,
    build_search_provider,
    PirateBaySourceDefinition,
)

__all__ = [
    "annotations",
    "Any",
    "Dict",
    "List",
    "Optional",
    "PirateBayClient",
    "PirateBaySearchService",
    "FieldSpec",
    "GroupSpec",
    "SearchSourceDefinition",
    "SearchPolicy",
    "MAGNET_CAPABILITIES",
    "build_search_provider",
    "PirateBaySourceDefinition",
]
