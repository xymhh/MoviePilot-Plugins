"""下载暂存水位的纯比较，供下载硬闸和健康诊断共享。"""

import shutil
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Tuple


MIN_FREE_DOWNLOAD_BYTES = 10 * 1024 * 1024 * 1024


def check_download_free_bytes(free_bytes: int, required_bytes: int = 0) -> Tuple[bool, str]:
    """只判断传入的可用字节样本；不读取磁盘或处理读取失败。"""
    required_bytes = max(0, int(required_bytes))
    if free_bytes < MIN_FREE_DOWNLOAD_BYTES + required_bytes:
        free_gb = free_bytes / (1024 ** 3)
        return False, (f"本地下载目录剩余空间不足：{free_gb:.1f}GB（需至少 10GB）"
                       + (f"，另需下载预留 {required_bytes / 1024 ** 3:.1f}GiB" if required_bytes else ""))
    return True, ""


_reservation_lock = threading.Lock()
_reserved = {}


@contextmanager
def reserve_download_space(directory: str, required_bytes: int):
    """同进程同文件系统原子预留；已落盘字节可能保守重复计算，绝不超额放行。"""
    required = int(required_bytes)
    if required <= 0:
        raise ValueError("下载文件大小未知，拒绝无容量预算下载")
    root = Path(directory)
    device = root.stat().st_dev
    with _reservation_lock:
        outstanding = _reserved.get(device, 0)
        allowed, reason = check_download_free_bytes(shutil.disk_usage(root).free, outstanding + required)
        if not allowed:
            raise ValueError(reason)
        _reserved[device] = outstanding + required
    try:
        yield
    finally:
        with _reservation_lock:
            remaining = _reserved[device] - required
            if remaining:
                _reserved[device] = remaining
            else:
                _reserved.pop(device, None)

