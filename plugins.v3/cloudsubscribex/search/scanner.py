"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ..search_core.scanner import (
    annotations,
    importlib,
    inspect,
    Path,
    Any,
    Dict,
    List,
    Optional,
    Type,
    logger,
    SearchSourceDefinition,
    SearchSourceRegistry,
    get_search_source_definitions,
)

__all__ = [
    "annotations",
    "importlib",
    "inspect",
    "Path",
    "Any",
    "Dict",
    "List",
    "Optional",
    "Type",
    "logger",
    "SearchSourceDefinition",
    "SearchSourceRegistry",
    "get_search_source_definitions",
]
