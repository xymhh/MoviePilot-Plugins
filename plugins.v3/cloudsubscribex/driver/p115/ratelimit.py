# ratelimit.py —— 限流与熔断：令牌桶、共享串行请求门控、上传熔断器（熔断器移植自 CSX upload_policy.UploadCircuitBreaker）。
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from random import uniform
from typing import Optional

try:
    import requests
except ImportError:  # pragma: no cover - requests 缺失时只认标准库瞬态异常
    requests = None

#: 上传熔断器默认：连续失败 5 次后打开。
UPLOAD_BREAKER_DEFAULT_THRESHOLD = 5
#: 上传熔断器默认冷却（秒）：打开后 5 分钟内新上传直接跳过。
UPLOAD_BREAKER_DEFAULT_COOLDOWN_SECONDS = 300.0

#: ``call()`` 默认重试的瞬态异常（与 ``drive.common`` 同款口径）。
if requests is not None:
    DRIVE_RETRY_EXCEPTIONS = (
        TimeoutError,
        ConnectionError,
        requests.exceptions.Timeout,
        requests.exceptions.ConnectionError,
    )
else:
    DRIVE_RETRY_EXCEPTIONS = (TimeoutError, ConnectionError)


class TokenBucket:
    """全局令牌桶：线程安全，控制面与数据面各用一个，不共用。

    令牌按 rate（个/秒）匀速补充，上限 capacity；acquire() 拿不到
    足够令牌时按 timeout 阻塞等待，超时返回 False。
    """

    def __init__(
        self,
        rate: float,
        capacity: float,
        initial_tokens: Optional[float] = None,
    ) -> None:
        self.rate = max(0.0, float(rate))
        self.capacity = max(0.0, float(capacity))
        #: 初始令牌数：默认满桶；传 0 即空桶起步（限速用：首个分片也要等
        #: 令牌攒够，不吃启动突发）。
        self._tokens = (
            self.capacity
            if initial_tokens is None
            else max(0.0, min(float(initial_tokens), self.capacity))
        )
        self._last_refill = time.monotonic()
        self._cond = threading.Condition()

    def _refill_locked(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        if elapsed > 0 and self.rate > 0:
            self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
        self._last_refill = now

    def acquire(self, n: float = 1, timeout: Optional[float] = None) -> bool:
        """取 n 个令牌；timeout=None 一直等到拿到，timeout=0 只试一次。

        返回 True 表示拿到，False 表示超时未拿到。
        """
        n = float(n)
        if n <= 0:
            return True
        if n > self.capacity:
            return False
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with self._cond:
            while True:
                self._refill_locked()
                if self._tokens >= n:
                    self._tokens -= n
                    return True
                if self.rate <= 0:
                    return False
                wait = (n - self._tokens) / self.rate
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return False
                    wait = min(wait, remaining)
                self._cond.wait(timeout=wait)

    def try_acquire(self, n: float = 1) -> bool:
        """非阻塞取 n 个令牌，拿不到立即返回 False。"""
        return self.acquire(n, timeout=0)

    def available(self) -> float:
        """当前可用令牌数（近似值，供观测）。"""
        with self._cond:
            self._refill_locked()
            return self._tokens


class DriveRateLimiter:
    """共享串行请求门控：按账号共享，最小间隔 + 抖动。

    控制面 API 调用前必经 acquire()；数据面分片 PUT 起步 pacing
    也可复用它（只平滑突发，不节流吞吐）。
    """

    def __init__(self, min_interval: float = 0.5, jitter_ratio: float = 0.2) -> None:
        self.min_interval = max(0.0, min(float(min_interval or 0.5), 60.0))
        self.jitter_ratio = max(0.0, min(float(jitter_ratio or 0.0), 0.5))
        self._last_request = 0.0
        self._lock = threading.Lock()

    def _next_interval(self) -> float:
        jitter = self.min_interval * self.jitter_ratio
        return self.min_interval + uniform(-jitter, jitter)

    def acquire(self) -> None:
        """阻塞等待，直到与上一次请求隔够最小间隔（含抖动）。"""
        with self._lock:
            elapsed = time.monotonic() - self._last_request
            interval = self._next_interval()
            if elapsed < interval:
                time.sleep(interval - elapsed)
            self._last_request = time.monotonic()

    def try_acquire(self) -> bool:
        """非阻塞：已隔够最小间隔时返回 True 并记下本次请求，否则 False。"""
        with self._lock:
            elapsed = time.monotonic() - self._last_request
            interval = self._next_interval()
            if elapsed < interval:
                return False
            self._last_request = time.monotonic()
            return True

    def call(
            self,
            func: Callable,
            *args,
            retry_exceptions: tuple[type[BaseException], ...] | None = None,
            max_retries: int = 2,
            initial_delay: float = 0.5,
            backoff_factor: float = 2.0,
            **kwargs,
    ):
        """限流执行请求，并仅对调用方指定的瞬态异常指数退避重试。

        与 ``drive.common.DriveRateLimiter.call`` 同款语义：每次尝试前
        先过最小间隔门控（``acquire()``）；只有 ``retry_exceptions``
        命中的瞬态异常才重试，其余异常直接抛出。补这个方法是因为
        ``strm/export_tree.py`` 的 ``P115StrmExport`` 无条件调
        ``limiter.call``，而 ``strm/service.py`` 从新驱动拿到的正是
        这个类的限流器——缺 ``call`` 时每次 STRM 增量都直接失败。
        """
        if retry_exceptions is None:
            retry_exceptions = DRIVE_RETRY_EXCEPTIONS
        retries = max(0, min(int(max_retries or 0), 5))
        delay = max(0.1, min(float(initial_delay or 0.5), 30.0))
        factor = max(1.0, min(float(backoff_factor or 2.0), 4.0))
        for attempt in range(retries + 1):
            self.acquire()
            try:
                return func(*args, **kwargs)
            except retry_exceptions:
                if attempt >= retries:
                    raise
                time.sleep(delay)
                delay = min(delay * factor, 60.0)


class CircuitBreaker:
    """115 上传熔断器：连续失败 N 次后打开，冷却期内新上传直接跳过，
    只放行秒传探针。

    状态机 closed → open → half_open → closed：连续失败计数只增不减，
    成功一次即清零；半开时放行下一次真实上传当探针，成功则关闭，
    失败则重新打开。

    线程安全；配置（阈值/冷却）每次使用时由调用方从插件配置重读，
    改配置不用重启。
    """

    def __init__(
        self,
        failure_threshold: int = UPLOAD_BREAKER_DEFAULT_THRESHOLD,
        cooldown_seconds: float = UPLOAD_BREAKER_DEFAULT_COOLDOWN_SECONDS,
    ) -> None:
        self._lock = threading.Lock()
        self._failure_threshold = max(1, int(failure_threshold))
        self._cooldown_seconds = max(5.0, float(cooldown_seconds))
        self._failures = 0
        self._open_until = 0.0
        self._half_open = False
        #: 上次打开（触发熔断）的 wall-clock 时间戳（秒），从未打开过为 None。
        self._last_opened_at: Optional[float] = None

    def configure(
        self,
        failure_threshold: Optional[int] = None,
        cooldown_seconds: Optional[float] = None,
    ) -> None:
        """热更新阈值/冷却（改配置后立即生效，不重置已有计数）。"""
        with self._lock:
            if failure_threshold is not None:
                self._failure_threshold = max(1, int(failure_threshold))
            if cooldown_seconds is not None:
                self._cooldown_seconds = max(5.0, float(cooldown_seconds))

    def state(self) -> str:
        """当前状态：closed / open / half_open。"""
        with self._lock:
            if self._open_until <= 0:
                return "closed"
            if time.monotonic() >= self._open_until:
                return "half_open"
            return "open"

    def can_upload(self) -> bool:
        """是否允许开始一次真实上传。冷却到期时自动转 half_open。"""
        with self._lock:
            if self._open_until <= 0:
                return True
            if time.monotonic() >= self._open_until:
                self._half_open = True
                return True
            return False

    def allow_rapid_probe(self) -> bool:
        """秒传探针是否放行：始终 True，不受熔断影响。"""
        return True

    def record_success(self) -> None:
        """一次上传成功：清零失败计数、关闭熔断器。"""
        with self._lock:
            self._failures = 0
            self._open_until = 0.0
            self._half_open = False

    def record_failure(self) -> None:
        """一次上传终态失败：计数 +1，达到阈值则打开冷却。"""
        with self._lock:
            self._failures += 1
            if self._failures >= self._failure_threshold:
                if self._open_until <= time.monotonic():
                    # 本次才由关闭转为打开：记下触发时间（已打开时重复
                    # 失败不再刷新，保留首次触发时间供状态查询）。
                    self._last_opened_at = time.time()
                self._open_until = time.monotonic() + self._cooldown_seconds
                self._half_open = False

    def last_opened_at(self) -> Optional[float]:
        """上次触发熔断的 wall-clock 时间戳（秒），从未触发过为 None。"""
        with self._lock:
            return self._last_opened_at

    def cooldown_remaining(self) -> float:
        """熔断剩余冷却秒数（未打开时为 0）。"""
        with self._lock:
            if self._open_until <= 0:
                return 0.0
            return max(0.0, self._open_until - time.monotonic())
