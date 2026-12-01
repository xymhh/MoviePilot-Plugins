"""转存后触发整理钩子：防抖 + 可插拔。

重构阶段 B：转存完成（结果落在 115 转存目录）后要不要触发整理，
由这里的钩子决定，不由 ``TransferService`` 直接调整理服务。

- ``OrganizeTrigger``：整理触发协议（``request_organize(paths)``）。
- ``DebouncedOrganizeTrigger``：防抖实现——每次成功转存都重置计时，
  静默 ``debounce_seconds``（默认 60 秒，内部常量）后只触发一次；
  一次批量转存（几十个文件）只跑一次整理，不是一文件一次。
- 默认 trigger 为空操作（只记日志）；阶段 C 绑定真正的整理服务
  （``bind_trigger(fn)``，``fn`` 为 callable 或 ``OrganizeTrigger``）。
- 开关（``organize_after_transfer``，默认开）由调用方（``TransferService``）
  在调 ``request_organize`` 之前判断，本模块只管防抖与转发。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable, List, Optional, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

__all__ = ["OrganizeTrigger", "DebouncedOrganizeTrigger", "NoOpOrganizeTrigger"]

#: 防抖窗口（秒）：一次批量转存内多次成功只触发一次整理。
DEBOUNCE_SECONDS = 60.0


@runtime_checkable
class OrganizeTrigger(Protocol):
    """整理触发协议：转存完成后请整理服务处理这些 115 路径。"""

    def request_organize(self, paths: List[str]) -> None:
        ...


class NoOpOrganizeTrigger:
    """默认 trigger：空操作，只记日志（阶段 C 绑定真正整理服务前用）。"""

    def request_organize(self, paths: List[str]) -> None:
        logger.debug("整理触发（空操作，未绑定整理服务）：%s", paths)


def _as_trigger(target: Any) -> OrganizeTrigger:
    """callable 或 OrganizeTrigger → OrganizeTrigger；其余一律空操作。"""
    if target is None:
        return NoOpOrganizeTrigger()
    if isinstance(target, OrganizeTrigger):
        return target
    if callable(target):
        class _CallableTrigger:
            def request_organize(self, paths: List[str]) -> None:
                target(list(paths))

        return _CallableTrigger()
    return NoOpOrganizeTrigger()


class DebouncedOrganizeTrigger:
    """防抖整理触发器。

    每次 ``request_organize`` 都把待整理路径收进集合并重置计时器；
    静默 ``debounce_seconds`` 后把整批路径一次性交给内层 trigger。
    ``bind_trigger`` 随时换内层 trigger（阶段 C 用它接整理服务）；
    ``flush`` 立即触发一次（测试 / 关闭时用）。
    """

    def __init__(
        self,
        trigger: Any = None,
        debounce_seconds: float = DEBOUNCE_SECONDS,
    ) -> None:
        self._trigger: OrganizeTrigger = _as_trigger(trigger)
        self._debounce_seconds = max(0.0, float(debounce_seconds or 0.0))
        self._lock = threading.Lock()
        self._pending: List[str] = []
        self._timer: Optional[threading.Timer] = None

    def bind_trigger(self, target: Any) -> None:
        """绑定 / 更换内层整理触发（callable 或 OrganizeTrigger）。"""
        with self._lock:
            self._trigger = _as_trigger(target)

    def request_organize(self, paths: List[str]) -> None:
        """收下一批待整理路径，重置防抖计时。"""
        incoming = [str(path or "").strip() for path in (paths or [])]
        incoming = [path for path in incoming if path]
        if not incoming:
            return
        with self._lock:
            for path in incoming:
                if path not in self._pending:
                    self._pending.append(path)
            if self._timer is not None:
                self._timer.cancel()
            if self._debounce_seconds <= 0:
                pending, self._pending = self._pending, []
                trigger = self._trigger
            else:
                self._timer = threading.Timer(
                    self._debounce_seconds, self._fire
                )
                self._timer.daemon = True
                self._timer.start()
                return
        self._fire_paths(pending, trigger)

    def flush(self) -> None:
        """立即触发一次待整理的路径（计时器未到也触发；无待整理时空操作）。"""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if not self._pending:
                return
            pending, self._pending = self._pending, []
            trigger = self._trigger
        self._fire_paths(pending, trigger)

    def _fire(self) -> None:
        with self._lock:
            self._timer = None
            if not self._pending:
                return
            pending, self._pending = self._pending, []
            trigger = self._trigger
        self._fire_paths(pending, trigger)

    @staticmethod
    def _fire_paths(pending: List[str], trigger: OrganizeTrigger) -> None:
        if not pending:
            return
        try:
            trigger.request_organize(list(pending))
        except Exception as error:  # noqa: BLE001 - 整理触发失败不影响转存结果
            logger.warning("触发整理失败：%s", error)
