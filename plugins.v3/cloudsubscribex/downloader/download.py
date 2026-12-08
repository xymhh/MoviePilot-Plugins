"""HTTP 文件下载引擎：分片并发下载（原 core/transfer.py 的下载部分）。

重构阶段 B：``HttpFileDownloadService`` 从 ``core/transfer.py`` 原样搬到
``downloader/download.py``（只改 import 路径与模块 docstring，行为不变）；
``core/transfer.py`` 的其余部分（``CrossDriveTransfer`` /
``LocalRapidUploadAdapter`` / ``CrossTransferTaskManager`` 及其辅助类）已
删除，其工作由 ``transfer.TransferService`` + ``driver-p115`` +
``upload.UploadService`` 接管。

本模块只依赖标准库 + ``requests`` + 插件内 ``core.aria2`` /
``domain.bypass_guard`` / ``core.cloud``，不依赖任何业务模块。
"""

from __future__ import annotations

import hashlib
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Event, Lock
from typing import Callable, Optional

import requests
from requests.adapters import HTTPAdapter

from app.log import logger

from ..core.aria2 import Aria2FileDownloadService, aria2_settings
from ..domain.bypass_guard import bypass_guard
from ..core.cloud import CloudFile

__all__ = ["HttpFileDownloadService", "file_checksum"]


def _fd_safe_workers(requested: int, ceiling: int = 256) -> int:
    """按进程文件句柄软上限收敛分片并发数。

    每个分片至少占一个 socket，句柄上限低时高并发会直接撞爆
    ``Errno 24 Too many open files``（并把速度拖到接近单连接水平）。
    插件加载时已尝试把 soft 抬到 65535；万一抬不动，这里兜底收敛。
    """
    try:
        import resource

        soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        soft = int(soft)
    except Exception:  # noqa: BLE001 - 取不到上限时按保守值处理
        return max(1, min(int(requested), 32))
    if soft <= 0:
        return max(1, min(int(requested), ceiling))
    return max(1, min(int(requested), max(8, soft // 8), ceiling))


class _RangeDownloadUnsupported(RuntimeError):
    pass



class _SpeedSampler:
    """按固定时间窗口计算平滑速度，避免并发分块回调产生瞬时尖峰。"""

    def __init__(self, window_seconds: float = 1.0):
        self._window_seconds = max(0.5, float(window_seconds or 1.0))
        self._sample_bytes = 0
        self._sample_time = time.monotonic()
        self._speed = 0.0

    def update(self, done: int) -> float:
        current = max(0, int(done or 0))
        now = time.monotonic()
        if current < self._sample_bytes:
            self._sample_bytes = current
            self._sample_time = now
            self._speed = 0.0
            return self._speed
        elapsed = now - self._sample_time
        if elapsed < self._window_seconds:
            return self._speed
        instant = max(0.0, (current - self._sample_bytes) / elapsed)
        self._speed = (
            instant if self._speed <= 0
            else self._speed * 0.65 + instant * 0.35
        )
        self._sample_bytes = current
        self._sample_time = now
        return self._speed


#: 校验和缓存：下载完算过一次，秒传前就不必再整文件读一遍（几十 GB 省几分钟）。
#: 键是 (绝对路径, 算法)，值是 (size, mtime_ns, 摘要)；文件被改写后签名对不上就重算。
_CHECKSUM_CACHE: "OrderedDict[tuple, tuple]" = OrderedDict()
_CHECKSUM_CACHE_LIMIT = 8
_CHECKSUM_CACHE_LOCK = Lock()



def file_checksum(path: str, algorithm: str) -> str:
    digest_name = algorithm.lower()
    target = Path(path)
    try:
        resolved = str(target.resolve())
        stat = target.stat()
        size, mtime = int(stat.st_size), int(stat.st_mtime_ns)
    except OSError:
        resolved, size, mtime = str(target), -1, -1
    key = (resolved, digest_name)
    with _CHECKSUM_CACHE_LOCK:
        cached = _CHECKSUM_CACHE.get(key)
        if cached and (size < 0 or (cached[0] == size and cached[1] == mtime)):
            _CHECKSUM_CACHE.move_to_end(key)
            return cached[2]
    digest = hashlib.new(digest_name)
    with target.open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    value = digest.hexdigest()
    with _CHECKSUM_CACHE_LOCK:
        _CHECKSUM_CACHE[key] = (size, mtime, value)
        while len(_CHECKSUM_CACHE) > _CHECKSUM_CACHE_LIMIT:
            _CHECKSUM_CACHE.popitem(last=False)
    return value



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



class _RetryablePartError(RuntimeError):
    """分片内可重试的失败（连接断、5xx、链接过期）：保留已落盘字节再续传。"""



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


#: 并行分段下载的断点续传状态（进程内内存，1.12.19 起不再写 .parts.json）：
#: （目标路径字符串，文件总字节，分片字节）→ 已完成分片起点的集合。
#: 下载成功后删条目；失败且不保留半截文件时也删；保留半截文件时留着，
#: 同进程内下次调用可续传；进程重启后自然清空，从头下。

_PARTS_MEMORY: dict[tuple[str, int, int], set[int]] = {}
_PARTS_MEMORY_LOCK = Lock()


def _parts_memory_key(target: Path, total: int, part_size: int) -> tuple[str, int, int]:
    return (str(target), int(total), int(part_size))


def _parts_memory_get(target: Path, total: int, part_size: int) -> set[int]:
    with _PARTS_MEMORY_LOCK:
        return set(
            _PARTS_MEMORY.get(_parts_memory_key(target, total, part_size)) or set()
        )


def _parts_memory_add(target: Path, total: int, part_size: int, start: int) -> None:
    with _PARTS_MEMORY_LOCK:
        _PARTS_MEMORY.setdefault(
            _parts_memory_key(target, total, part_size), set()
        ).add(int(start))


def _parts_memory_discard(target: Path) -> None:
    """删掉该目标的全部内存续传条目（文件删了、或回落串行下载时调用）。"""
    name = str(target)
    with _PARTS_MEMORY_LOCK:
        for key in [key for key in _PARTS_MEMORY if key[0] == name]:
            _PARTS_MEMORY.pop(key, None)


def _parts_memory_for(target: Path, total: int) -> tuple[int, set[int]]:
    """返回该目标当前内存里的（分片字节，已完成分片起点集合）；没有返回 (0, set())。"""
    name = str(target)
    with _PARTS_MEMORY_LOCK:
        for (key_name, key_total, part_size), completed in _PARTS_MEMORY.items():
            if key_name == name and key_total == int(total):
                return int(part_size), set(completed)
    return 0, set()



class HttpFileDownloadService:
    """把 Provider 的临时下载地址解析器适配为流式文件下载能力。

    分片并发下载的实现与 115-station 里 Go 版夸克中继下载器对齐（16MB 级
    分片、可续传、直链失效自动刷新重试），不再依赖外部下载器。
    """

    #: 自适应分片的上下界：小于 8MB 的片会让 Range 请求数暴涨，
    #: 大于 64MB 的片在慢链路上重试代价太高。
    MIN_PART_SIZE = 8 * 1024 * 1024
    MAX_PART_SIZE = 64 * 1024 * 1024
    #: 单连接读取块：256KB → 1MB，高并发下少一个量级的 GIL 切换。
    READ_CHUNK = 1024 * 1024

    def __init__(
            self,
            resolver: Callable[[CloudFile], tuple[str, dict]],
            timeout: int = 300,
            concurrency: int = 5,
            part_size: int = 0,
            link_refresh_interval: float = 30.0,
            link_max_age: float = 20 * 60.0,
            max_retries: int = 6,
    ):
        self._resolver = resolver
        self._timeout = timeout
        self._link_refresh_interval = float(link_refresh_interval)
        self._link_max_age = float(link_max_age)
        # 云盘 CDN 普遍按「单连接」限速（夸克约 100~200KB/s），提速只能靠并发连接数叠加
        self._concurrency = max(1, min(int(concurrency or 5), 64))
        # 0 = 自适应（见 _part_size_for）；显式给值时至少 1MB
        self._part_size = max(0, int(part_size or 0))
        self._max_retries = max(1, min(int(max_retries or 6), 12))
        self._delegate = None
        settings = aria2_settings()
        if settings.enabled:
            self._delegate = Aria2FileDownloadService(
                resolver, timeout=timeout, concurrency=concurrency,
                part_size=part_size, link_refresh_interval=link_refresh_interval,
                link_max_age=link_max_age, max_retries=max_retries,
            )

    @property
    def _request_timeout(self) -> tuple[int, int]:
        # CDN 大文件分段可能长时间无数据，不能把调用方配置的 300 秒硬截断为 30 秒。
        return 15, min(max(30, self._timeout), 120)

    def _part_size_for(self, total: int) -> int:
        """分片大小：显式配置优先，否则按「每线程 2 片」自适应。"""
        if self._part_size:
            return max(1024 * 1024, self._part_size)
        if total <= 0:
            return 16 * 1024 * 1024
        target = total // max(1, self._concurrency * 2)
        target = max(self.MIN_PART_SIZE, min(self.MAX_PART_SIZE, target))
        # 对齐到 4MB，内存续传按 part_size 比对
        return (target // (4 * 1024 * 1024)) * (4 * 1024 * 1024) or self.MIN_PART_SIZE

    def _create_session(self) -> requests.Session:
        """复用连接的下载 session。

        每个分片都新建连接会耗尽容器文件描述符（Errno 24 Too many open files），
        这里按并发上限建连接池并复用，socket 数被池大小夹住。
        """
        session = requests.Session()
        adapter = HTTPAdapter(
            pool_connections=max(2, self._concurrency),
            pool_maxsize=max(2, self._concurrency),
            max_retries=0,
            pool_block=True,
        )
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        return session

    def _load_completed_ranges(
            self, target: Path, total: int, ranges: list[tuple[int, int]],
            part_size: int,
    ) -> set[int]:
        """读进程内内存里的已完成分片（1.12.19 起不再读 .parts.json）。

        文件不存在、大小与 total 对不上、分片起点不在当前分片表里时，
        一律返回空集（从头下），绝不把半截稀疏文件误认成已完成。
        """
        if not target.is_file():
            return set()
        try:
            if target.stat().st_size != total:
                return set()
        except OSError:
            return set()
        completed = _parts_memory_get(target, total, part_size)
        valid_starts = {start for start, _ in ranges}
        if not completed.issubset(valid_starts):
            return set()
        return completed

    def _download_serial(
            self, refresher: _LinkRefresher, session: requests.Session,
            file_item: CloudFile, target: Path, gate: _ProgressGate,
            stop_requested=None,
    ) -> str:
        """单连接下载（源盘不支持 Range 时兜底）；有半截文件时从断点续。"""
        resume_from = target.stat().st_size if target.is_file() else 0
        emptied = False
        for attempt in range(1, self._max_retries + 1):
            url, headers = refresher.get(refresh=attempt > 1)
            request_headers = dict(headers)
            if resume_from > 0:
                request_headers["Range"] = f"bytes={resume_from}-"
            try:
                with session.get(
                        url,
                        headers=request_headers,
                        stream=True,
                        timeout=self._request_timeout,
                ) as response:
                    if response.status_code not in (200, 206):
                        if resume_from > 0 and response.status_code == 416:
                            resume_from = 0
                            continue
                        if (
                                response.status_code >= 500
                                or response.status_code in (401, 403, 404, 410, 429)
                        ):
                            raise _RetryablePartError(f"HTTP {response.status_code}")
                        raise _RangeDownloadUnsupported(f"HTTP {response.status_code}")
                    if resume_from > 0 and response.status_code == 200:
                        # 服务端忽略了 Range：只能从头下
                        resume_from = 0
                    if resume_from:
                        gate.seed(resume_from)
                    mode = "ab" if resume_from else "wb"
                    with target.open(mode) as handle:
                        for chunk in response.iter_content(self.READ_CHUNK):
                            if stop_requested and stop_requested():
                                raise InterruptedError
                            if not chunk:
                                continue
                            handle.write(chunk)
                            gate.add(len(chunk))
                    if target.stat().st_size <= 0:
                        raise RuntimeError("源网盘下载为空文件")
                    gate.flush()
                    return str(target)
            except (_RangeDownloadUnsupported, InterruptedError):
                raise
            except (requests.RequestException, OSError, _RetryablePartError):
                if emptied and attempt >= self._max_retries:
                    raise
                if not emptied:
                    # 首次失败：保留已落盘部分，下次从断点续
                    emptied = True
                if attempt >= self._max_retries:
                    raise
                time.sleep(min(8.0, float(2 ** (attempt - 1))))
                resume_from = target.stat().st_size if target.is_file() else 0
        raise RuntimeError("源网盘下载重试次数用尽")

    def _fetch_part(
            self, session: requests.Session, refresher: _LinkRefresher,
            target: Path, start: int, end: int, gate: _ProgressGate,
            stop_requested, abort_event: Event,
    ) -> None:
        """下载一个分片；失败保留已落盘字节，下一次从断点续。"""
        want = end - start + 1
        offset = 0
        last_error: Optional[BaseException] = None
        for attempt in range(1, self._max_retries + 1):
            if abort_event.is_set():
                raise InterruptedError
            url, headers = refresher.get(refresh=attempt > 1)
            request_headers = dict(headers)
            request_headers["Range"] = f"bytes={start + offset}-{end}"
            try:
                with session.get(
                        url,
                        headers=request_headers,
                        stream=True,
                        timeout=self._request_timeout,
                ) as response:
                    if response.status_code != 206:
                        if (
                                response.status_code >= 500
                                or response.status_code in (401, 403, 404, 410, 429)
                        ):
                            raise _RetryablePartError(f"HTTP {response.status_code}")
                        raise _RangeDownloadUnsupported(
                            f"HTTP {response.status_code}"
                        )
                    content_range = str(response.headers.get("Content-Range") or "")
                    if not content_range.lower().startswith(
                            f"bytes {start + offset}-{end}/".lower()
                    ):
                        raise _RangeDownloadUnsupported(
                            f"无效 Content-Range: {content_range or '空'}"
                        )
                    with target.open("r+b") as handle:
                        handle.seek(start + offset)
                        for chunk in response.iter_content(self.READ_CHUNK):
                            if (
                                    abort_event.is_set()
                                    or (stop_requested and stop_requested())
                            ):
                                raise InterruptedError
                            if not chunk:
                                continue
                            handle.write(chunk)
                            offset += len(chunk)
                            gate.add(len(chunk))
                if offset != want:
                    raise _RetryablePartError(
                        f"分片长度不足 {offset}/{want}（{start}-{end}）"
                    )
                return
            except (_RangeDownloadUnsupported, InterruptedError):
                raise
            except (requests.RequestException, OSError, _RetryablePartError) as error:
                last_error = error
                if attempt >= self._max_retries:
                    break
                # 直链过期要立刻换新链，普通抖动给指数退避
                time.sleep(min(8.0, float(2 ** (attempt - 1))))
        raise _RetryablePartError(
            f"分片 {start}-{end} 重试 {self._max_retries} 次仍失败：{last_error}"
        )

    def _download_parallel(
            self, refresher: _LinkRefresher, session: requests.Session,
            total: int, target: Path, gate: _ProgressGate,
            stop_requested=None,
    ) -> str:
        part_size = self._part_size_for(total)
        ranges = [
            (start, min(total - 1, start + part_size - 1))
            for start in range(0, total, part_size)
        ]
        worker_count = min(self._concurrency, len(ranges))
        safe_workers = _fd_safe_workers(worker_count)
        if safe_workers < worker_count:
            logger.warning(
                f"按文件句柄上限收敛分段下载并发数：{worker_count} -> {safe_workers}"
            )
            worker_count = safe_workers
        if worker_count <= 1:
            raise _RangeDownloadUnsupported
        logger.info(
            f"分段下载启用：{worker_count} 并发连接 × "
            f"{part_size // (1024 * 1024)}MB 分片 → {target.name}"
        )

        abort_event = Event()
        completed = self._load_completed_ranges(target, total, ranges, part_size)
        if not completed:
            with target.open("wb") as handle:
                handle.truncate(total)
        gate.seed(sum(end - start + 1 for start, end in ranges if start in completed))
        pending_ranges = [value for value in ranges if value[0] not in completed]
        if not pending_ranges:
            _parts_memory_discard(target)
            gate.flush()
            return str(target)

        def download_part(byte_range: tuple[int, int]) -> None:
            start, _end = byte_range
            self._fetch_part(
                session, refresher, target, byte_range[0], byte_range[1],
                gate, stop_requested, abort_event,
            )
            with progress_lock:
                completed.add(start)
                _parts_memory_add(target, total, part_size, start)

        progress_lock = Lock()
        executor = ThreadPoolExecutor(
            max_workers=worker_count,
            thread_name_prefix="cloudsubscribe-range-download",
        )
        futures = [executor.submit(download_part, value) for value in pending_ranges]
        try:
            for future in as_completed(futures):
                future.result()
        except Exception:
            abort_event.set()
            for future in futures:
                future.cancel()
            raise
        finally:
            executor.shutdown(wait=True, cancel_futures=True)
        _parts_memory_discard(target)
        gate.flush()
        return str(target)

    def download_file(self, file_item: CloudFile, local_path: str,
                      progress_callback=None, stop_requested=None,
                      preserve_partial: bool = False) -> str:
        if self._delegate is not None:
            try:
                return self._delegate.download_file(
                    file_item, local_path, progress_callback,
                    stop_requested, preserve_partial,
                )
            except InterruptedError:
                # 用户主动停止：直接上抛，不要回落重下。
                raise
            except Exception as error:
                # aria2 是旁路加速能力：失败只记账并回落内置下载器，绝不打断转存
                bypass_guard.note("aria2", error)
                logger.warning(
                    f"aria2 下载失败，回落内置下载器：{file_item.name}（{error}）"
                )
                self._delegate = None
        refresher = _LinkRefresher(
            lambda: self._resolver(file_item),
            refresh_interval=self._link_refresh_interval,
            max_age=self._link_max_age,
        )
        if not refresher.get()[0]:
            raise RuntimeError("源网盘未返回下载地址")
        target = Path(local_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        total = int(file_item.size or 0)
        gate = _ProgressGate(progress_callback, total)

        session = self._create_session()
        try:
            if self._concurrency > 1 and total > self._part_size_for(total):
                try:
                    return self._download_parallel(
                        refresher, session, total, target, gate, stop_requested,
                    )
                except _RangeDownloadUnsupported as error:
                    logger.warning(
                        f"源盘不支持分段下载（{error}），回落单线程顺序下载："
                        f"{file_item.name}（实际并发 {self._concurrency}）"
                    )
                    # 403/失效链接也会走到这里，回退前先尝试换取新链接
                    refresher.get(refresh=True)
                    target.unlink(missing_ok=True)
                    _parts_memory_discard(target)
                    gate.seed(0)
            return self._download_serial(
                refresher, session, file_item, target, gate, stop_requested,
            )
        except Exception:
            if not preserve_partial:
                target.unlink(missing_ok=True)
                _parts_memory_discard(target)
            raise
        finally:
            session.close()
