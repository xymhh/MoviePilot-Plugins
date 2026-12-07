"""兼容转接：实现已在 P2 第 2 步搬到 transfer_engine/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 transfer_engine import。
"""

from ..transfer_engine.hooks import (
    annotations,
    logging,
    threading,
    Any,
    List,
    Optional,
    Protocol,
    runtime_checkable,
    logger,
    __all__,
    DEBOUNCE_SECONDS,
    OrganizeTrigger,
    NoOpOrganizeTrigger,
    _as_trigger,
    DebouncedOrganizeTrigger,
)

__all__ = [
    "OrganizeTrigger",
    "DebouncedOrganizeTrigger",
    "NoOpOrganizeTrigger",
]
