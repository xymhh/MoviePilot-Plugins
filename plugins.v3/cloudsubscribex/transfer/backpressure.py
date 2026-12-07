"""兼容转接：实现已在 P2 第 2 步搬到 transfer_engine/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 transfer_engine import。
"""

from ..transfer_engine.backpressure import (
    annotations,
    logging,
    threading,
    time,
    Callable,
    Dict,
    Optional,
    logger,
    __all__,
    DEFAULT_BACKPRESSURE_THRESHOLD,
    MIN_BACKPRESSURE_THRESHOLD,
    MAX_BACKPRESSURE_THRESHOLD,
    BACKPRESSURE_WAIT_TIMEOUT_SECONDS,
    BACKPRESSURE_ENTRY_TTL_SECONDS,
    _CONDITION_WAIT_CHUNK_SECONDS,
    clamp_backpressure_threshold,
    BackpressureGate,
)

__all__ = [
    "BackpressureGate",
    "DEFAULT_BACKPRESSURE_THRESHOLD",
    "BACKPRESSURE_WAIT_TIMEOUT_SECONDS",
    "BACKPRESSURE_ENTRY_TTL_SECONDS",
    "clamp_backpressure_threshold",
]
