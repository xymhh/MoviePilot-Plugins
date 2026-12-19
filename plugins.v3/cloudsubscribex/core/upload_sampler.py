"""仪表盘上传进度采样器（3.9.15-dev.17）。

主流程上传走 MP 核心，进度唯一来源是 MP 核心 ProgressHelper 快照
（只有百分比，无字节和速度）。本采样器每 2 秒读一次：

* 身份来源：pending 后处理记录里带 mp_organize、未 moved_at 的项
  （与 SyncRuntimeService._organizing_entries_from_pending 同口径）；
  src_path 是 MP 整理触发时拼的本地路径，与 MP 核心 transfer_process
  用的字符串一致，所以 md5(src_path) 就是快照键。
* 秒传判定：入库成功但从未出现过进度快照 = 秒传，不进卡片；只认
  enable=True 且 value<100 的快照（终态残留 24 小时才过期，别把已
  完成的又显示出来）。
* 速度：插件侧采样推导（两次百分比差 × 文件大小 / 时间差）。
* 写回：复活的 core/upload_progress.py 登记表；数值变化时调
  owner._mark_runtime_changed() 推 SSE；_runtime_snapshot() 的
  uploads 键由 build_upload_snapshot_entries() 从登记表读。

纯标准库 + 惰性 app 导入：MP 核心不可用（单测）时采样返回 False，
绝不抛异常到调用方。采样线程是 daemon，插件停用时 stop。
"""

import hashlib
import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .upload_progress import (
    remove as _remove_entry,
)
from .upload_progress import (
    report as _report_entry,
)
from .upload_progress import (
    snapshot_upload_progress as _snapshot_entries,
)

# 标准库日志（本模块不引 app.*，单测可直接加载；MP 运行时透传到根日志）。
_logger = logging.getLogger(__name__)

_SAMPLE_INTERVAL_SECONDS = 2.0
# 终态快照在 MP 核心里残留 24 小时：只认 enable=True 且 value<100，
# 终态（enable=False / value>=100）一律不算在传。
_LIVE_VALUE_MAX = 100.0


def _md5_path(src_path: str) -> str:
    """MP 核心 transfer_process 的快照键：md5(本地路径字符串)。

    与 app.foundation.crypto.HashUtils.md5(str) 同值（utf-8 编码后
    hexdigest）；这里用标准库 hashlib，不引 MP 核心模块。
    """
    return hashlib.md5(str(src_path or "").encode("utf-8")).hexdigest()


def _read_mp_snapshot(src_path: str) -> Optional[Dict[str, Any]]:
    """读 MP 核心 ProgressHelper 快照；读不到 / 核心不可用返回 None。"""
    try:
        from app.runtime.progress import ProgressHelper
    except Exception:
        return None
    try:
        snapshot = ProgressHelper(_md5_path(src_path)).get()
    except Exception:
        return None
    return snapshot if isinstance(snapshot, dict) else None


class UploadProgressSampler:
    """一次采样 = 读 pending 项 → 读 MP 快照 → 写登记表 → 推 SSE。

    ``progress_reader`` / ``monotonic`` 可注入（单测用假快照与假时钟）；
    默认走真实 MP 核心与 time.monotonic。实例自己记上一轮 (uploaded,
    时间)，速度按两次采样差推导。
    """

    def __init__(
            self,
            progress_reader: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
            monotonic: Optional[Callable[[], float]] = None,
    ) -> None:
        self._progress_reader = progress_reader or _read_mp_snapshot
        self._monotonic = monotonic or time.monotonic
        self._prev: Dict[str, Any] = {}
        self._reported: Dict[str, float] = {}

    def sample_once(self, owner: Any) -> bool:
        """采样一轮；有数值变化时推 SSE，返回是否变化。"""
        try:
            handler = getattr(owner, "_sync_handler", None)
            get_pending = getattr(handler, "get_pending_finalize_tasks", None)
            if not callable(get_pending):
                return False
            pending_items = get_pending()
        except Exception:
            return False
        now = self._monotonic()
        live_keys = set()
        changed = False
        for item in pending_items or []:
            if not isinstance(item, dict):
                continue
            mp_organize = item.get("mp_organize")
            if not isinstance(mp_organize, dict) or not mp_organize:
                continue
            if item.get("moved_at"):
                continue
            src_path = str(mp_organize.get("src_path") or "").strip()
            if not src_path:
                continue
            try:
                total = float(item.get("file_size") or 0)
            except (TypeError, ValueError):
                total = 0.0
            if total <= 0:
                continue
            try:
                snapshot = self._progress_reader(src_path)
            except Exception:
                continue
            if not isinstance(snapshot, dict):
                continue
            # 只认在传快照：秒传从未出现快照（不进卡片）；终态残留
            # （enable=False 或 value>=100）也不进卡片。
            if snapshot.get("enable") is not True:
                continue
            try:
                value = float(snapshot.get("value") or 0)
            except (TypeError, ValueError):
                continue
            if value < 0 or value >= _LIVE_VALUE_MAX:
                continue
            uploaded = value / 100.0 * total
            previous = self._prev.get(src_path)
            if (
                    previous is not None
                    and now > float(previous[1])
                    and uploaded >= float(previous[0])
            ):
                speed = (uploaded - float(previous[0])) / (now - float(previous[1]))
            else:
                # 首轮采样没有基线、或重传（uploaded 回退）时速度记 0，
                # 下一轮再推导；不瞎猜。
                speed = 0.0
            self._prev[src_path] = (uploaded, now)
            file_name = Path(src_path).name or src_path
            _report_entry(src_path, file_name, total, uploaded, speed)
            live_keys.add(src_path)
            # 已传字节或速度任一变化都推 SSE：传停了速度归零时卡片
            # 也要及时变 0，不能只看字节。
            reported = (uploaded, speed)
            if self._reported.get(src_path) != reported:
                self._reported[src_path] = reported
                changed = True
        # 清掉不再在传的条目：已完成 / 秒传 / pending 已出队。
        try:
            current_entries = _snapshot_entries(max_age_seconds=3600.0)
        except Exception:
            current_entries = []
        for entry in current_entries or []:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("key") or "").strip()
            if key and key not in live_keys:
                _remove_entry(key)
                self._prev.pop(key, None)
                self._reported.pop(key, None)
                changed = True
        if changed:
            mark_changed = getattr(owner, "_mark_runtime_changed", None)
            if callable(mark_changed):
                try:
                    mark_changed()
                except Exception:
                    _logger.debug("推运行态变化失败", exc_info=True)
        return changed


def build_upload_snapshot_entries() -> List[Dict[str, Any]]:
    """把登记表拼成 _runtime_snapshot() 的 uploads 键。

    每项 {key, file_name, media_title, tmdb_id, total, uploaded,
    speed, progress}；media 解析复用 downloader_view 的同款函数。
    读失败返回 []——快照绝不能因上传进度坏掉。
    """
    try:
        from .downloader_view import (
            _parse_upload_media_title,
            _parse_upload_tmdb_id,
        )
    except Exception:
        return []
    try:
        entries = _snapshot_entries()
    except Exception:
        return []
    uploads: List[Dict[str, Any]] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        try:
            key = str(entry.get("key") or "").strip()
            file_name = str(entry.get("file_name") or "").strip()
            total = float(entry.get("total") or 0)
            uploaded = float(entry.get("uploaded") or 0)
            speed = float(entry.get("speed") or 0)
        except (TypeError, ValueError):
            continue
        if not key or not file_name or total <= 0:
            continue
        uploads.append({
            "key": key,
            "file_name": file_name,
            "media_title": _parse_upload_media_title(file_name),
            "tmdb_id": _parse_upload_tmdb_id(file_name),
            "total": total,
            "uploaded": min(uploaded, total),
            "speed": max(0.0, speed),
            "progress": round(min(uploaded, total) / total * 100, 2),
        })
    return uploads


def start_upload_sampler(owner: Any, interval_seconds: float = _SAMPLE_INTERVAL_SECONDS) -> bool:
    """启动上传进度采样线程（幂等：已启动时先停旧线程再起新线程）。

    采样失败只记日志、不影响插件主流程；线程是 daemon，随进程结束。
    """
    try:
        stop_upload_sampler(owner)
        stop_event = threading.Event()
        sampler = UploadProgressSampler()
        interval = max(0.5, float(interval_seconds or _SAMPLE_INTERVAL_SECONDS))

        def _run() -> None:
            while not stop_event.is_set():
                try:
                    sampler.sample_once(owner)
                except Exception:
                    _logger.debug("上传进度采样一轮失败", exc_info=True)
                stop_event.wait(interval)

        thread = threading.Thread(
            target=_run, daemon=True, name="cloudsubscribe-upload-sampler",
        )
        owner._upload_sampler_stop = stop_event
        owner._upload_sampler_thread = thread
        thread.start()
        return True
    except Exception:
        return False


def stop_upload_sampler(owner: Any) -> None:
    """停上传进度采样线程（插件停用时调用；没有线程时无操作）。"""
    try:
        stop_event = getattr(owner, "_upload_sampler_stop", None)
        if stop_event is not None:
            stop_event.set()
    except Exception:
        _logger.debug("停上传进度采样器失败", exc_info=True)
    try:
        owner._upload_sampler_stop = None
        owner._upload_sampler_thread = None
    except Exception:
        _logger.debug("清上传进度采样器状态失败", exc_info=True)
