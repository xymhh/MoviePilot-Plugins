"""兼容转接：实现已在 P2 第 2 步搬到 transfer_engine/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 transfer_engine import。
"""

from ..transfer_engine.service import (
    annotations,
    logging,
    re,
    time,
    uuid,
    Path,
    Event,
    Lock,
    Semaphore,
    Thread,
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    Optional,
    normalize_file_info,
    _SpeedSampler,
    BackpressureGate,
    DebouncedOrganizeTrigger,
    logger,
    __all__,
    DEFAULT_TRANSFER_DIR,
    DEFAULT_DOWNLOAD_DIR,
    QUOTA_FREE_METHODS,
    _LOCAL_NAME_MAX_CHARS,
    _sanitize_local_name,
    _normalize_task_media,
    TransferService,
)

__all__ = [
    "TransferService",
]
