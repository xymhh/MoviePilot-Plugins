"""下载器协议：来源网盘（夸克等）→ 本地文件。

重构阶段 B（Howard 2026-12-01 12:17 纠正）：只有 115 是驱动；夸克
等来源不是驱动，只是一个下载器——用 cookie 解析分享链接、下载到
本地，再经 ``driver-p115`` 上传到 115。本协议就是“来源 = 下载器”
的契约：只管“解析出文件 + 下载到本地”，不碰 115、不注册存储接口。

文件信息形态：``resolve`` 返回 dict（``id`` / ``name`` / ``size`` /
``sha1`` / ``md5``，其余字段原样保留）；``download`` 接受 dict 或
``CloudFile``，两者都按属性/键取值。
"""

from __future__ import annotations

import time
from threading import Lock
from typing import Any, Callable, Dict, Optional, Protocol, runtime_checkable

from app.log import logger

__all__ = ["Downloader", "FileInfo", "normalize_file_info"]


#: ``resolve`` 返回 / ``download`` 接受的文件信息。
FileInfo = Dict[str, Any]


def normalize_file_info(file_info: Any) -> Dict[str, Any]:
    """把 dict 或 CloudFile 归一化为 dict（键缺失时为空串/0）。"""
    if isinstance(file_info, dict):
        raw = file_info
        getter = raw.get
    else:
        getter = lambda key, default=None: getattr(file_info, key, default)  # noqa: E731
        raw = {}
    info: Dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    info.setdefault("id", str(getter("id") or ""))
    info.setdefault("name", str(getter("name") or ""))
    try:
        info.setdefault("size", int(getter("size") or 0))
    except (TypeError, ValueError):
        info["size"] = 0
    info.setdefault("sha1", str(getter("sha1") or ""))
    info.setdefault("md5", str(getter("md5") or ""))
    return info


@runtime_checkable
class Downloader(Protocol):
    """来源下载器：解析分享链接 → 下载到本地目录。"""

    def resolve(self, share_url: str) -> FileInfo:
        """解析分享链接，返回第一个文件的文件信息。

        分享里有多个文件时返回第一个（调用方要指定文件时先用
        ``resolve_many`` 或直接传 ``file_info``）。解析失败抛错。
        """
        ...

    def download(
        self,
        file_info: Any,
        dest_dir: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> str:
        """把 ``file_info`` 下载到 ``dest_dir``，返回本地完整路径。"""
        ...


class _LinkRefresher:
    """按需刷新源盘直链。

    长任务（几十 GB）里直链可能被限速或过期，原先整段下载复用同一个直链，
    一旦失效所有分片都会失败。这里在分片读取失败后重新取链，并对刷新做节流，
    避免并发分片同时打爆取链接口。
    """

    def __init__(
            self,
            resolver: Callable[[], tuple[str, dict]],
            refresh_interval: float = 30.0,
            max_age: float = 20 * 60.0,
    ):
        self._resolver = resolver
        self._refresh_interval = max(0.0, float(refresh_interval))
        self._max_age = max(self._refresh_interval, float(max_age))
        self._url = ""
        self._headers: dict = {}
        self._resolved_at = 0.0
        self._lock = Lock()

    def get(self, refresh: bool = False) -> tuple[str, dict]:
        with self._lock:
            now = time.time()
            age = now - self._resolved_at
            should_refresh = (
                    not self._url
                    or age >= self._max_age
                    or (refresh and age >= self._refresh_interval)
            )
            if should_refresh:
                url, headers = self._resolver()
                if url:
                    if self._url and url != self._url:
                        logger.info("已刷新源盘直链，继续断点续传")
                    self._url = str(url)
                    self._headers = dict(headers or {})
                    # 分段/Range 下载必须拿原始字节，禁止传输层压缩
                    self._headers.setdefault("Accept-Encoding", "identity")
                    self._resolved_at = now
                elif not self._url:
                    self._resolved_at = now
            return self._url, dict(self._headers)


class _ProgressGate:
    """进度回调节流：200ms 或 1% 才回调一次。

    旧实现每 256KB 回调一次，1GB 文件要回调 4000 次，而回调会写任务表 +
    唤醒上传线程——高频写库本身就是下载跑不快的原因之一。
    """

    def __init__(self, callback, total: int, min_interval: float = 0.2):
        self._callback = callback
        self._total = max(0, int(total or 0))
        self._min_interval = max(0.05, float(min_interval))
        self._done = 0
        self._last_at = 0.0
        self._last_done = 0
        self._lock = Lock()

    @property
    def done(self) -> int:
        with self._lock:
            return self._done

    def add(self, size: int) -> None:
        if not self._callback or size <= 0:
            return
        with self._lock:
            self._done += size
            now = time.monotonic()
            step = max(1, self._total // 100) if self._total else 0
            due = (
                    self._last_at == 0.0
                    or now - self._last_at >= self._min_interval
                    or (step and self._done - self._last_done >= step)
                    or (self._total and self._done >= self._total)
            )
            if not due:
                return
            self._last_at = now
            self._last_done = self._done
            done = self._done
        self._callback(done, self._total)

    def seed(self, size: int) -> None:
        """续传时把「已经下过的字节」计入，进度条才不会从 0 跳。"""
        with self._lock:
            self._done = max(0, int(size or 0))
            self._last_done = self._done

    def flush(self) -> None:
        if not self._callback:
            return
        with self._lock:
            done, total = self._done, self._total
        self._callback(done, total)
