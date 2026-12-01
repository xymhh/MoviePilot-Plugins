"""115 上传实时进度登记表（进程内）。

3.1.5：唯一的写入方（115网盘CS版适配器 U115CSStorage）已删除，
写入函数（report/remove/heartbeat）随之一并删除；登记表只剩读出
（snapshot_upload_progress）与清空（clear_upload_progress）。
下载管理页的上传投影在没有条目时返回空，不再有实时上传卡。
文件保留：core/downloader_view.py 仍在读 snapshot_upload_progress()。

纯标准库，不 import 插件其他模块，避免循环导入。所有函数永不抛
异常到调用方：内部 try/except 保护，失败时静默——进度展示绝不能
影响上传本身。

登记表 key 是上传的本地文件名；速度是“自首次记录以来的平均速度”；
uploaded 比上次小（整文件重传）时重置速度基线。
"""

import threading
import time
from typing import Any, Dict, List

_LOCK = threading.Lock()
_ENTRIES: Dict[str, Dict[str, Any]] = {}


def snapshot_upload_progress(max_age_seconds: float = 30.0) -> List[Dict[str, Any]]:
    """返回未过期的进度条目列表，并清理过期条目。

    过期按 updated_at 与 time.monotonic() 的差算；max_age_seconds<=0
    时只保留“刚刚”记录的条目（基本等于全清，仅测试用）。
    """
    try:
        try:
            max_age = float(max_age_seconds)
        except (TypeError, ValueError):
            max_age = 30.0
        now = time.monotonic()
        with _LOCK:
            expired = [
                name
                for name, entry in _ENTRIES.items()
                if now - float(entry.get("updated_at") or 0) > max_age
            ]
            for name in expired:
                _ENTRIES.pop(name, None)
            return [dict(entry) for entry in _ENTRIES.values()]
    except Exception:
        return []


def clear_upload_progress() -> None:
    """清空登记表（测试与插件重载用）。"""
    try:
        with _LOCK:
            _ENTRIES.clear()
    except Exception:
        return


