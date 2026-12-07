"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.dian115.definition import (
    annotations,
    threading,
    Any,
    Dict,
    List,
    Optional,
    Dian115Error,
    SearchPolicy,
    POINTS_CAPABILITIES,
    build_search_provider,
    CheckinDefinition,
    FieldSpec,
    GroupSpec,
    SearchSourceDefinition,
    build_checkin_definition,
    Dian115SourceDefinition,
)

__all__ = [
    "annotations",
    "threading",
    "Any",
    "Dict",
    "List",
    "Optional",
    "Dian115Error",
    "SearchPolicy",
    "POINTS_CAPABILITIES",
    "build_search_provider",
    "CheckinDefinition",
    "FieldSpec",
    "GroupSpec",
    "SearchSourceDefinition",
    "build_checkin_definition",
    "Dian115SourceDefinition",
]
