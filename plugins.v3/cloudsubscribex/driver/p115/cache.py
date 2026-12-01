# cache.py —— 驱动层缓存：纯标准库实现，不依赖 app.*，可脱离 MP 独立测试。
from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Union

#: 路径类型：str 或 os.PathLike。
PathLike = Union[str, os.PathLike]

#: SHA1 缓存上限（条）；满了整体清空，不做 LRU。
SHA1_CACHE_MAXSIZE = 64

#: SHA1 分块大小：8MB。
SHA1_CHUNK_SIZE = 8 * 1024 * 1024


class TTLCache:
    """线程安全的 TTL 缓存（maxsize、ttl 秒）。

    满了淘汰最久未使用的条目；过期条目在访问时惰性清理。
    """

    def __init__(self, maxsize: int = 128, ttl: float = 1800.0) -> None:
        self.maxsize = max(1, int(maxsize))
        self.ttl = max(0.0, float(ttl))
        self._lock = threading.Lock()
        self._data: "OrderedDict[Any, tuple[Any, float]]" = OrderedDict()

    def _now(self) -> float:
        return time.monotonic()

    def get(self, key: Any, default: Any = None) -> Any:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return default
            value, expires_at = entry
            if self.ttl > 0 and self._now() >= expires_at:
                del self._data[key]
                return default
            self._data.move_to_end(key)
            return value

    def set(self, key: Any, value: Any) -> None:
        with self._lock:
            if key in self._data:
                del self._data[key]
            elif len(self._data) >= self.maxsize:
                self._data.popitem(last=False)
            expires_at = self._now() + self.ttl if self.ttl > 0 else float("inf")
            self._data[key] = (value, expires_at)

    def delete(self, key: Any) -> None:
        with self._lock:
            self._data.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


class IdPathCache:
    """目录 id ↔ 路径双向缓存（TTL 30 分钟，maxsize 4096）。

    改名 / 移动 / 删除时调用 remove() 双向失效，避免旧映射残留。
    """

    def __init__(self, maxsize: int = 4096, ttl: float = 30 * 60) -> None:
        self.id_to_dir = TTLCache(maxsize=maxsize, ttl=ttl)
        self.dir_to_id = TTLCache(maxsize=maxsize, ttl=ttl)

    def add_cache(self, id: int, directory: str) -> None:
        old_directory = self.id_to_dir.get(str(id))
        if old_directory and old_directory != directory:
            self.dir_to_id.delete(old_directory)

        old_id = self.dir_to_id.get(directory)
        if old_id and old_id != str(id):
            self.id_to_dir.delete(str(old_id))

        self.id_to_dir.set(str(id), directory)
        self.dir_to_id.set(directory, str(id))

    def get_dir_by_id(self, id: int) -> Optional[str]:
        return self.id_to_dir.get(str(id))

    def get_id_by_dir(self, directory: str) -> Optional[int]:
        _id = self.dir_to_id.get(directory)
        if _id is None:
            return None
        try:
            return int(_id)
        except (TypeError, ValueError):
            return None

    def remove(
        self, id: Optional[int] = None, directory: Optional[str] = None
    ) -> None:
        if id is not None:
            directory = self.id_to_dir.get(str(id))
            if directory:
                self.id_to_dir.delete(str(id))
                self.dir_to_id.delete(directory)
        elif directory is not None:
            _id = self.dir_to_id.get(directory)
            if _id:
                self.dir_to_id.delete(directory)
                self.id_to_dir.delete(str(_id))
        else:
            raise ValueError("id 和 directory 至少需要提供一个")

    def clear(self) -> None:
        self.id_to_dir.clear()
        self.dir_to_id.clear()


class ItemIdCache:
    """文件详情缓存：id → 文件详情 dict（TTL 30 分钟）。"""

    def __init__(self, maxsize: int = 4096, ttl: float = 30 * 60) -> None:
        self.id_to_item = TTLCache(maxsize=maxsize, ttl=ttl)

    def add_cache(self, id: int, item: dict) -> None:
        self.id_to_item.set(str(id), item)

    def get_item(self, id: int) -> Optional[dict]:
        return self.id_to_item.get(str(id))

    def remove(self, id: int) -> None:
        self.id_to_item.delete(str(id))

    def clear(self) -> None:
        self.id_to_item.clear()


def _hint_sequential_read(fileobj) -> None:
    """向内核声明顺序读，触发预读以减少大文件哈希的随机停顿。"""
    fadvise = getattr(os, "posix_fadvise", None)
    if fadvise is None:
        return
    try:
        fadvise(fileobj.fileno(), 0, 0, os.POSIX_FADV_SEQUENTIAL)
    except (OSError, ValueError):
        pass


def calc_sha1(path: PathLike) -> str:
    """计算文件 SHA1，返回大写 hex；8MB 分块，POSIX 用顺序预读提示。"""
    sha1 = hashlib.sha1()
    with open(path, "rb") as f:
        _hint_sequential_read(f)
        while True:
            chunk = f.read(SHA1_CHUNK_SIZE)
            if not chunk:
                break
            sha1.update(chunk)
    return sha1.hexdigest().upper()


class Sha1Cache:
    """整文件 SHA1 缓存（上限 64 条）。

    键为 ``路径:大小:mtime_ns:inode``，POSIX 再加 ``ctime_ns``；
    满了整体清空而非 LRU；读中途文件变化则不缓存。
    """

    def __init__(self, maxsize: int = SHA1_CACHE_MAXSIZE) -> None:
        self.maxsize = max(1, int(maxsize))
        self._lock = threading.Lock()
        self._cache: Dict[str, str] = {}

    def _cache_key(self, path: PathLike, file_stat: os.stat_result) -> str:
        mtime_ns = getattr(file_stat, "st_mtime_ns", None)
        if mtime_ns is None:
            mtime_ns = int(file_stat.st_mtime * 1_000_000_000)
        inode = getattr(file_stat, "st_ino", 0)
        path_str = os.fspath(path)
        if os.name == "posix":
            ctime_ns = getattr(file_stat, "st_ctime_ns", None)
            if ctime_ns is None:
                ctime_ns = int(file_stat.st_ctime * 1_000_000_000)
            return f"{path_str}:{file_stat.st_size}:{mtime_ns}:{ctime_ns}:{inode}"
        return f"{path_str}:{file_stat.st_size}:{mtime_ns}:{inode}"

    def get(self, path: PathLike) -> Optional[str]:
        try:
            file_stat = os.stat(path)
        except OSError:
            return None
        key = self._cache_key(path, file_stat)
        with self._lock:
            return self._cache.get(key)

    def calc(self, path: PathLike) -> str:
        """计算文件 SHA1，命中缓存时直接返回；读中途文件变化则不写入缓存。"""
        cached = self.get(path)
        if cached:
            return cached
        try:
            begin_key = self._cache_key(path, os.stat(path))
        except OSError:
            begin_key = None
        value = calc_sha1(path)
        if begin_key is not None:
            try:
                end_key = self._cache_key(path, os.stat(path))
            except OSError:
                end_key = None
            if end_key != begin_key:
                return value
            with self._lock:
                if len(self._cache) >= self.maxsize:
                    self._cache.clear()
                self._cache[begin_key] = value
        return value

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._cache)
