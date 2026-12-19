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
from typing import Any, Dict, List, Optional

_LOCK = threading.Lock()
_ENTRIES: Dict[str, Dict[str, Any]] = {}


def report(
        key: str,
        file_name: str,
        total: float,
        uploaded: float,
        speed: Optional[float] = None,
) -> None:
    """写入 / 更新一条上传进度（3.9.15-dev.17 复活的写入侧）。

    采样器每 2 秒调一次：``key`` 是本地源路径（唯一），``file_name``
    是 basename，``total`` / ``uploaded`` 是字节数，``speed`` 是本次
    采样推导的字节/秒（None 时沿用上一次的速度，新条目记 0）。
    ``uploaded`` 比上次小（整文件重传）时速度归零重算——调用方传的
    speed 已经是按本次采样算好的，这里只存不推导。
    """
    try:
        key_text = str(key or "").strip()
        file_name_text = str(file_name or "").strip()
        total_value = max(0.0, float(total or 0))
        uploaded_value = max(0.0, float(uploaded or 0))
        if not key_text or not file_name_text or total_value <= 0:
            return
        with _LOCK:
            previous = _ENTRIES.get(key_text) or {}
            try:
                speed_value = float(speed) if speed is not None else float(
                    previous.get("speed") or 0
                )
            except (TypeError, ValueError):
                speed_value = 0.0
            _ENTRIES[key_text] = {
                "key": key_text,
                "file_name": file_name_text,
                "total": total_value,
                "uploaded": min(uploaded_value, total_value),
                "speed": max(0.0, speed_value),
                "updated_at": time.monotonic(),
            }
    except Exception:
        return


def remove(key: str) -> None:
    """删一条上传进度（上传结束 / 秒传 / 不再整理中时调用）。"""
    try:
        key_text = str(key or "").strip()
        if not key_text:
            return
        with _LOCK:
            _ENTRIES.pop(key_text, None)
    except Exception:
        return


def heartbeat(key: str) -> None:
    """只刷一条记录的 updated_at（无新进度、但上传仍在时保活）。"""
    try:
        key_text = str(key or "").strip()
        if not key_text:
            return
        with _LOCK:
            entry = _ENTRIES.get(key_text)
            if entry is not None:
                entry["updated_at"] = time.monotonic()
    except Exception:
        return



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


