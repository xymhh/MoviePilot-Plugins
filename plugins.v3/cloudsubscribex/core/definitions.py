"""兼容转接：实现已在 P2 第 0 步搬到 domain/definitions.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.definitions import。
"""

from ..domain.definitions import (
    CheckinDefinition,
    DriverDefinition,
    FieldSpec,
    GroupSpec,
    SearchSourceDefinition,
    build_checkin_definition,
    checkin_mode_options,
)

__all__ = [
    "CheckinDefinition",
    "DriverDefinition",
    "FieldSpec",
    "GroupSpec",
    "SearchSourceDefinition",
    "build_checkin_definition",
    "checkin_mode_options",
]
