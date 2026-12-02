"""上传背压（Q4，3.2.0）：下载与上传之间的流量阀。

背景：下载与上传之间没有任何等待关系——夸克下载器一直往本地落盘，
上传（秒传探针未命中时走分片上传）跟不上时本地文件越堆越多，成功后
本地文件还保留 24 小时（残留清理默认保留期）。这道门卡在下载开始前：
同时在途的**非秒传**文件数达到阈值就让新任务等着，上传终态（成功 /
失败 / 取消）后才放行。

计数口径：已开始下载或已下载待上传的非秒传文件数。下载开始前 +1，
上传终态后 −1（``try/finally`` 保证释放）。秒传命中的文件不计数：
下载前探针（``driver/p115/upload.py:290 rapid_upload``）命中就不进
在途集合——探针调用点不在本模块，由协调员在
``subscribe/engine/transfer_ops.py`` 的 ``_transfer_file_impl`` 调
``TransferService.create`` 之前插入（见本模块末尾的集成说明）。

生效条件：只在 ``organize_after_upload`` 开时生效。开关关、阈值 0、
或调用方没传开关读取器（开关状态未知）时门自动失效（老行为），
绝不在未知状态下限流。

实现：``threading.Condition``，等待者在条件上挂起，上传终态时
``notify_all``，不轮询。等待超时（默认 30 分钟）返回 False，调用方
把任务记 failed（原因“等待上传超时”）。计数条目带时间戳，超龄
（默认 1 小时）自动过期并记日志——防止某个任务崩了没释放就把门
永久堵死。
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Dict, Optional

logger = logging.getLogger(__name__)

__all__ = [
    "BackpressureGate",
    "DEFAULT_BACKPRESSURE_THRESHOLD",
    "BACKPRESSURE_WAIT_TIMEOUT_SECONDS",
    "BACKPRESSURE_ENTRY_TTL_SECONDS",
    "clamp_backpressure_threshold",
]

#: 默认阈值：同时在途的非秒传文件数上限（与转移任务并发上限 2 对齐）。
DEFAULT_BACKPRESSURE_THRESHOLD = 2
#: 阈值合法区间：0 = 关闭（老行为），上限 10。
MIN_BACKPRESSURE_THRESHOLD = 0
MAX_BACKPRESSURE_THRESHOLD = 10
#: 门前等待超时（秒）：30 分钟等不到上传终态，任务记 failed。
BACKPRESSURE_WAIT_TIMEOUT_SECONDS = 30 * 60
#: 在途条目超龄（秒）：1 小时没释放就视为泄漏，自动过期并记日志。
BACKPRESSURE_ENTRY_TTL_SECONDS = 3600
#: 条件等待单次最长挂起（秒）：到期只为复查超龄条目与开关变化，
#: 不是轮询——无释放通知时等待者不消耗 CPU。
_CONDITION_WAIT_CHUNK_SECONDS = 30.0


def clamp_backpressure_threshold(value: object) -> int:
    """钳制背压阈值到 0–10；非法值回落默认 2。0 = 关闭。"""
    try:
        threshold = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_BACKPRESSURE_THRESHOLD
    return max(MIN_BACKPRESSURE_THRESHOLD,
               min(threshold, MAX_BACKPRESSURE_THRESHOLD))


class BackpressureGate:
    """上传背压门：计数器 + ``threading.Condition``。

    构造参数：

    - ``threshold_getter``：零参 callable，现读配置
      ``cross_transfer_backpressure_threshold``；不传时用默认 2。
    - ``organize_enabled_getter``：零参 callable，现读开关
      ``organize_after_upload``；**不传时门恒关闭**（开关状态未知，
      按老行为放行，绝不在未知状态下限流）。协调员在插件壳构造
      ``TransferService`` 时传入
      ``lambda: bool(getattr(self, "_organize_after_upload", False))``。
    - ``wait_timeout_s``：门前等待超时（秒），默认 30 分钟；单测可注入
      小值模拟超时（不要用真实 30 分钟等待）。
    - ``entry_ttl_s``：在途条目超龄（秒），默认 1 小时。
    - ``time_fn``：时间源（默认 ``time.time``），只用于条目时间戳与
      超龄判断；等待超时用真实单调时钟，不受它影响。

    对外接口（协调员集成探针调用点时用，见模块末尾）：

    - ``acquire(key, timeout_s=None) -> bool``：等空位并占位；超时
      返回 False。``key`` 已占位 / 已标记秒传 / 门未启用时直接 True。
    - ``release(key) -> bool``：上传终态后释放占位并 ``notify_all``。
    - ``register_nonrapid(key) -> bool``：非阻塞占位（= ``acquire``
      超时 0 秒）；满了返回 False，调用方再决定等还是 defer。
    - ``mark_rapid(key) -> bool``：秒传命中——该 key 永不计数；已占位
      的立即释放。key 非空即返回 True（已标记）。
    - ``probe_hit(key)`` / ``probe_miss(key, timeout_s=None)``：
      探针语义别名，分别等于 ``mark_rapid`` / ``acquire``。
    - ``snapshot() -> dict``：首页显示用
      ``{paused, pending_nonrapid, threshold}``。
    - ``purge_expired(now=None) -> int``：清掉超龄条目并记日志，
      返回清理数。
    """

    def __init__(
        self,
        *,
        threshold_getter: Optional[Callable[[], object]] = None,
        organize_enabled_getter: Optional[Callable[[], bool]] = None,
        wait_timeout_s: float = BACKPRESSURE_WAIT_TIMEOUT_SECONDS,
        entry_ttl_s: float = BACKPRESSURE_ENTRY_TTL_SECONDS,
        time_fn: Callable[[], float] = time.time,
    ) -> None:
        self._threshold_getter = threshold_getter
        self._organize_enabled_getter = organize_enabled_getter
        self._wait_timeout_s = max(0.0, float(wait_timeout_s))
        self._entry_ttl_s = max(0.0, float(entry_ttl_s))
        self._time = time_fn
        self._cond = threading.Condition(threading.Lock())
        #: 在途非秒传条目：key -> 登记时间（``time_fn()``）。
        self._pending: Dict[str, float] = {}
        #: 探针已命中秒传的 key：key -> 标记时间；永不计数，超龄后清理。
        self._rapid: Dict[str, float] = {}

    # -- 配置读取 --

    @property
    def threshold(self) -> int:
        """当前阈值（钳制 0–10；读配置失败回落默认 2）。"""
        getter = self._threshold_getter
        if getter is None:
            return DEFAULT_BACKPRESSURE_THRESHOLD
        try:
            return clamp_backpressure_threshold(getter())
        except Exception as error:  # noqa: BLE001 - 读配置失败回落默认值
            logger.debug("读背压阈值失败，回落默认 %s：%s",
                         DEFAULT_BACKPRESSURE_THRESHOLD, error)
            return DEFAULT_BACKPRESSURE_THRESHOLD

    @property
    def enabled(self) -> bool:
        """门是否启用：开关开且阈值 > 0。

        开关读取器没传（状态未知）或读失败时一律视为关——fail-closed
        到老行为，不在未知状态下限流。
        """
        getter = self._organize_enabled_getter
        if getter is None:
            return False
        try:
            organize_on = bool(getter())
        except Exception as error:  # noqa: BLE001 - 读开关失败视为关
            logger.debug("读 organize_after_upload 开关失败，背压门关闭：%s",
                         error)
            return False
        return organize_on and self.threshold > 0

    @property
    def paused(self) -> bool:
        """首页显示用：门是否处于暂停进新下载的状态（= 未启用）。"""
        return not self.enabled

    @property
    def pending_nonrapid(self) -> int:
        """当前在途非秒传文件数（先清超龄条目再数）。"""
        with self._cond:
            self._purge_expired_locked()
            return len(self._pending)

    def snapshot(self) -> Dict[str, object]:
        """首页显示快照：``{paused, pending_nonrapid, threshold}``。"""
        with self._cond:
            self._purge_expired_locked()
            threshold = self.threshold
            organize_on = self._organize_on_locked()
            return {
                "paused": not (organize_on and threshold > 0),
                "pending_nonrapid": len(self._pending),
                "threshold": threshold,
            }

    def _organize_on_locked(self) -> bool:
        getter = self._organize_enabled_getter
        if getter is None:
            return False
        try:
            return bool(getter())
        except Exception as error:  # noqa: BLE001 - 读开关失败视为关
            logger.debug("读 organize_after_upload 开关失败，背压门关闭：%s",
                         error)
            return False

    # -- 占位 / 释放（门的核心） --

    def acquire(self, key: str, timeout_s: Optional[float] = None) -> bool:
        """等空位并占位；超时返回 False（调用方把任务记 failed）。

        ``key`` 是同一文件的稳定标识：探针调用点用
        ``f"sha1:{sha1.upper()}"``，没有 sha1 时用 ``f"task:{task_id}"``。
        同一个 key 两次调 ``acquire`` 只计一次（幂等）：探针未命中时
        已在 ``create`` 之前占位，``TransferService._run`` 再调不会
        重复计数、也不会自己等自己。门未启用或 key 已标记秒传时直接
        返回 True，不占位。
        """
        key = str(key or "").strip()
        if not key:
            raise ValueError("背压占位 key 不能为空")
        timeout = self._wait_timeout_s if timeout_s is None else max(
            0.0, float(timeout_s)
        )
        deadline = time.monotonic() + timeout
        with self._cond:
            if not self._organize_on_locked() or self.threshold <= 0:
                return True
            if key in self._rapid:
                return True
            if key in self._pending:
                return True
            while True:
                self._purge_expired_locked()
                if not self._organize_on_locked() or self.threshold <= 0:
                    # 等待中途开关关了 / 阈值归 0：门失效，直接放行不占位。
                    return True
                if key in self._rapid:
                    return True
                if len(self._pending) < self.threshold:
                    self._pending[key] = self._time()
                    return True
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.warning(
                        "背压等待超时（%.0f 秒）：%s 未等到上传终态，"
                        "在途非秒传 %d 个（阈值 %d）",
                        timeout, key, len(self._pending), self.threshold,
                    )
                    return False
                self._cond.wait(
                    timeout=min(remaining, _CONDITION_WAIT_CHUNK_SECONDS)
                )

    def release(self, key: str) -> bool:
        """上传终态（成功 / 失败 / 取消）后释放占位并唤醒等待者。

        key 未占位时是空操作（门未启用时 ``acquire`` 没占位，
        ``finally`` 里照常调 ``release`` 即可），返回是否真的释放了一个条目。
        """
        key = str(key or "").strip()
        if not key:
            return False
        with self._cond:
            removed = self._pending.pop(key, None) is not None
            if removed:
                self._cond.notify_all()
            return removed

    def register_nonrapid(self, key: str) -> bool:
        """非阻塞占位：有空位就占上返回 True，满了返回 False（不等）。

        供探针调用点在不愿阻塞时用；满了调用方再调 ``acquire(key)``
        等待，或把这次转移 defer 到下一轮。
        """
        return self.acquire(key, timeout_s=0)

    # -- 探针语义 --

    def mark_rapid(self, key: str) -> bool:
        """秒传命中：该 key 永不计入背压。

        已占位的立即释放并唤醒等待者；未占位的记下来，
        之后 ``acquire`` 同一个 key 直接放行不占位。
        key 非空即返回 True（已标记秒传）。
        """
        key = str(key or "").strip()
        if not key:
            return False
        with self._cond:
            self._rapid[key] = self._time()
            removed = self._pending.pop(key, None) is not None
            if removed:
                self._cond.notify_all()
            return True

    def probe_hit(self, key: str) -> bool:
        """探针命中（秒传）别名：等于 ``mark_rapid(key)``。"""
        return self.mark_rapid(key)

    def probe_miss(self, key: str,
                   timeout_s: Optional[float] = None) -> bool:
        """探针未命中（非秒传）别名：等于 ``acquire(key, timeout_s)``。

        命中返回 True（已占位）；超时返回 False，调用方不应开始下载。
        """
        return self.acquire(key, timeout_s=timeout_s)

    # -- 超龄清理 --

    def purge_expired(self, now: Optional[float] = None) -> int:
        """清掉超龄（默认 1 小时）的在途条目与秒传标记，返回清理数。"""
        with self._cond:
            return self._purge_expired_locked(now=now)

    def _purge_expired_locked(self, now: Optional[float] = None) -> int:
        current = self._time() if now is None else float(now)
        if self._entry_ttl_s <= 0:
            return 0
        expired = [
            key for key, registered_at in self._pending.items()
            if current - float(registered_at) > self._entry_ttl_s
        ]
        for key in expired:
            del self._pending[key]
            logger.warning(
                "背压在途条目超龄过期（%.0f 秒未释放）：%s，疑似任务崩了没释放",
                self._entry_ttl_s, key,
            )
        stale_rapid = [
            key for key, marked_at in self._rapid.items()
            if current - float(marked_at) > self._entry_ttl_s
        ]
        for key in stale_rapid:
            del self._rapid[key]
        removed = len(expired) + len(stale_rapid)
        if expired:
            self._cond.notify_all()
        return removed


#: 集成说明（协调员在 ``subscribe/engine/transfer_ops.py`` 加探针调用点时用）
#:
#: 1. 探针位置：``_transfer_file_impl`` 调
#:    ``TransferService.create_from_cloud_file(download_only=True)``
#:    之前，源 sha1 已知（``transfer_ops.py:1157`` 附近）。驱动纯探针是
#:    ``driver/p115/upload.py:290 rapid_upload(sha1, size, target)``，
#:    只探针不传数据；不要调 ``upload/service.py``（它明确不实现探针）。
#: 2. key 口径：``key = f"sha1:{sha1.strip().upper()}"``，与
#:    ``TransferService._run`` 门里算 key 的口径一致（有 sha1 用 sha1，
#:    没有用 ``f"task:{task_id}"``），同一个 key 两边只计一次。
#: 3. 命中：``gate.probe_hit(key)``（= ``mark_rapid``）——不计入背压，
#:    之后 ``_run`` 里 ``acquire`` 同 key 直接放行；下载仍可进行（秒传
#:    文件下载完即上传完，不堆本地）。
#: 4. 未命中：``gate.probe_miss(key)``（= ``acquire``，默认等 30 分钟）——
#:    有空位返回 True 并占位，随后 ``create``；超时返回 False，不要
#:    ``create``，本次记 failed（原因“等待上传超时”），下一轮再试。
#:    不愿在探针点阻塞时改调 ``gate.register_nonrapid(key)``（不等，
#:    满了返回 False），再由 ``_run`` 门里等。
#: 5. 释放：上传终态由 ``TransferService._run`` 的 ``finally`` 统一
#:    ``release(key)``，探针调用点**不要**自己释放；任务取消同样走
#:    ``_run`` 的 ``finally``。只有一种例外：``probe_miss`` 占位后
#:    ``create`` 之前就失败/放弃的，调用方必须自己 ``release(key)``，
#:    否则该条目要等 1 小时超龄才过期。
#: 6. 门的开关与阈值：插件壳在 ``_init_transfer_service`` 里给
#:    ``TransferService`` 传 ``backpressure_threshold_getter`` 与
#:    ``backpressure_organize_enabled_getter``（读
#:    ``_cross_transfer_backpressure_threshold`` /
#:    ``_organize_after_upload``）；开关关或阈值 0 时门自动失效，
#:    ``probe_hit`` / ``probe_miss`` 退化为空操作式放行。
