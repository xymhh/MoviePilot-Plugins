"""订阅终态 STRM 队列：显式状态机 + 终态完成事件。

阶段 D 从 ``SyncHandler``（原 ``subscribe/engine/service.py``）拆出。
此前终态判定是隐式的（文件定位到 / 失败满 N 次 / 超时），没有状态机、
没有终态事件；外部（API/前端/漏斗）无法直接问“这条到终态了吗”，终态
历史要去另一张表（重试索引）查。本模块是终态的唯一归属：

- 状态机：``pending → running → done/failed``（失败可回队重试）；
- 入队时盖 ``pending`` 戳（``SyncHandler._queue_file_finalize_batch``）；
- 监控取到到期项时盖 ``running`` 戳（``PostprocessService``）；
- 终态写表点（``PostprocessService._write_terminal_state``）盖终态戳、
  写终态历史表、发终态完成事件。

状态只在记录 dict 的 ``state`` 字段上流转；终态历史另存一张插件数据表
（``terminal_offline_strm``，默认只留最近 500 条），与待处理表
（``pending_offline_strm``）分开。终态历史写失败不阻塞终态结算（只记
日志）；事件订阅回调抛错同样不阻塞（总线内部吞掉并记日志）。

漏斗双写说明：``funnel_route`` 为真的记录仍同时进漏斗行与待处理表——
两者以 ``pending_key`` 为连接键，漏斗 worker 终态时弹记录、离线监控
跳过漏斗记录（见 ``SyncHandler._queue_file_finalize_batch`` 的 B2 热修复
与 ``FunnelService.repair_orphan_pending_records``）。本阶段不解耦这处
双写：孤儿修复与“入队失败走旧流水线”回退都依赖这条共享记录；解耦需
另立漏斗专属终态表并迁移孤儿修复逻辑，不在阶段 D 范围。终态事件是
两条驱动的汇合点：离线监控经 ``_write_terminal_state`` 发，漏斗拦截/
跳过路（不经过 ``_write_terminal_state``）在 ``funnel.py`` 内直接发，
挂起（held）不是终态，不发。

本模块只依赖标准库，可独立导入、独立单测。
"""

from __future__ import annotations

import copy
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

# -- 状态机 ---------------------------------------------------------------
PENDING = "pending"
RUNNING = "running"
DONE = "done"
FAILED = "failed"

TERMINAL_STATES = frozenset({DONE, FAILED})

#: 待处理表键：与 SyncHandler._OFFLINE_PENDING_KEY 同值，定义只留一处
#: 在 SyncHandler；这里是 TerminalQueue 的默认值（构造时由 SyncHandler
#: 显式传入，见 service.py）。
PENDING_KEY = "pending_offline_strm"
#: 终态历史表键：终态记录（done/failed）另存，与待处理表分开。
TERMINAL_KEY = "terminal_offline_strm"
#: 终态历史保留条数上限（按终态时间先后淘汰最旧的）。
TERMINAL_HISTORY_LIMIT = 500

_VALID_TRANSITIONS: Dict[str, frozenset] = {
    PENDING: frozenset({RUNNING, DONE, FAILED}),
    RUNNING: frozenset({DONE, FAILED, PENDING}),
    DONE: frozenset(),
    FAILED: frozenset({PENDING}),
}


def state_of(record: Optional[Dict[str, Any]]) -> str:
    """记录的显式终态状态；老记录没有 ``state`` 字段时按旧语义回退。

    - ``finalize_dead`` 为真 → ``failed``（旧的判死标记）；
    - 其余无 ``state`` 的在队记录 → ``pending``。
    """
    if not isinstance(record, dict):
        return PENDING
    state = str(record.get("state") or "").strip().lower()
    if state in (PENDING, RUNNING, DONE, FAILED):
        return state
    if record.get("finalize_dead"):
        return FAILED
    return PENDING


def is_terminal_state(state: str) -> bool:
    """该状态是否为终态（done/failed）。"""
    return str(state or "").strip().lower() in TERMINAL_STATES


def can_transition(from_state: str, to_state: str) -> bool:
    """状态转移是否合法；同态转移视为无操作（合法）。"""
    from_state = str(from_state or "").strip().lower()
    to_state = str(to_state or "").strip().lower()
    if from_state == to_state:
        return True
    return to_state in _VALID_TRANSITIONS.get(from_state, frozenset())


def stamp_pending(record: Dict[str, Any]) -> Dict[str, Any]:
    """入队盖戳：显式 ``pending`` 态（重登记即全新尝试，旧终态戳清掉）。"""
    record["state"] = PENDING
    record.pop("terminal_at", None)
    record.pop("terminal_reason", None)
    return record


def stamp_running(record: Dict[str, Any]) -> Dict[str, Any]:
    """监控取到到期项盖戳：``pending/running → running``。"""
    record["state"] = RUNNING
    return record


def stamp_terminal(
        record: Dict[str, Any], outcome: str, reason: str = ""
) -> Dict[str, Any]:
    """盖终态戳：``done``/``failed`` + 终态时间与原因。"""
    outcome = str(outcome or "").strip().lower()
    if outcome not in TERMINAL_STATES:
        raise ValueError(f"终态 outcome 非法：{outcome!r}")
    record["state"] = outcome
    record["terminal_at"] = time.time()
    record["terminal_reason"] = str(reason or "")
    return record


# -- 终态完成事件 ---------------------------------------------------------
@dataclass
class TerminalEvent:
    """一条待终态记录到达终态时发出的事件。

    ``outcome`` 为 ``done``/``failed``；``status`` 为旧口径的中文终态
    （``成功``/``失败``，与 ``_write_terminal_state`` 的参数一致）；
    ``record`` 是终态时刻的记录快照（深拷贝，订阅方改了不影响存储）。
    """

    pending_key: str
    outcome: str
    status: str
    reason: str = ""
    record: Dict[str, Any] = field(default_factory=dict)
    emitted_at: float = 0.0


_SUBSCRIBERS: List[Callable[[TerminalEvent], None]] = []
_SUBSCRIBERS_LOCK = threading.Lock()


def subscribe_terminal_event(
        callback: Callable[[TerminalEvent], None],
) -> Callable[[], None]:
    """订阅终态完成事件；返回取消订阅函数。"""
    with _SUBSCRIBERS_LOCK:
        _SUBSCRIBERS.append(callback)

    def _unsubscribe() -> None:
        with _SUBSCRIBERS_LOCK:
            try:
                _SUBSCRIBERS.remove(callback)
            except ValueError:
                pass

    return _unsubscribe


def emit_terminal_event(event: TerminalEvent) -> None:
    """发出终态完成事件；订阅回调抛错不阻塞调用方（只记日志）。"""
    with _SUBSCRIBERS_LOCK:
        callbacks = list(_SUBSCRIBERS)
    for callback in callbacks:
        try:
            callback(event)
        except Exception as error:  # noqa: BLE001 - 回调异常不阻塞终态结算
            logger.debug(f"终态事件订阅回调异常（已忽略）：{error}", exc_info=True)


# -- 终态队列 -------------------------------------------------------------
class TerminalQueue:
    """终态 STRM 队列的状态机归属：待处理表 + 终态历史表 + 终态事件。

    ``get_data``/``save_data`` 是插件数据存取回调（``SyncHandler`` 的
    ``_get_data``/``_save_data``）；两者为 None 时（测试/未就绪）读到空、
    写操作静默跳过，调用方按旧路走。
    """

    def __init__(
            self,
            get_data: Optional[Callable[[str], Any]] = None,
            save_data: Optional[Callable[[str, Any], None]] = None,
            pending_key: str = PENDING_KEY,
            terminal_key: str = TERMINAL_KEY,
            history_limit: int = TERMINAL_HISTORY_LIMIT,
            lock: Optional[threading.RLock] = None,
    ):
        self._get_data = get_data
        self._save_data = save_data
        self._pending_key = pending_key
        self._terminal_key = terminal_key
        self._history_limit = max(1, int(history_limit or TERMINAL_HISTORY_LIMIT))
        self._lock = lock or threading.RLock()

    # -- 待处理表 --
    def load_pending(self) -> Dict[str, Dict[str, Any]]:
        """读待处理表（缺存储时返回空 dict，不抛错）。"""
        if not callable(self._get_data):
            return {}
        return dict(self._get_data(self._pending_key) or {})

    def save_pending(self, pending: Dict[str, Dict[str, Any]]) -> None:
        """写待处理表（缺存储时静默跳过）。"""
        if callable(self._save_data):
            self._save_data(self._pending_key, pending)

    def get_pending(self, pending_key: str) -> Optional[Dict[str, Any]]:
        """取单条待处理记录（不存在返回 None）。"""
        record = self.load_pending().get(str(pending_key or ""))
        return dict(record) if isinstance(record, dict) else None

    # -- 终态历史表 --
    def load_terminal_history(self) -> Dict[str, Dict[str, Any]]:
        """读终态历史表（缺存储时返回空 dict）。"""
        if not callable(self._get_data):
            return {}
        return dict(self._get_data(self._terminal_key) or {})

    def get_terminal(self, pending_key: str) -> Optional[Dict[str, Any]]:
        """查某条记录是否已到终态：返回终态历史里的快照，否则 None。"""
        record = self.load_terminal_history().get(str(pending_key or ""))
        return dict(record) if isinstance(record, dict) else None

    def _append_terminal_history(self, pending_key: str, record: Dict[str, Any]) -> None:
        """终态历史追加一条（超限淘汰最旧）；写失败只记日志，不阻塞结算。"""
        if not callable(self._get_data) or not callable(self._save_data):
            return
        try:
            with self._lock:
                history = dict(self._get_data(self._terminal_key) or {})
                history[str(pending_key)] = copy.deepcopy(record)
                while len(history) > self._history_limit:
                    history.pop(next(iter(history)))
                self._save_data(self._terminal_key, history)
        except Exception as error:  # noqa: BLE001 - 历史写失败不阻塞终态结算
            logger.debug(f"终态历史写失败（已忽略）：{error}", exc_info=True)

    # -- 状态流转 --
    def stamp_pending(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """入队盖 ``pending`` 戳（见模块级同名函数）。"""
        return stamp_pending(record)

    def stamp_running(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """监控取到盖 ``running`` 戳（见模块级同名函数）。"""
        return stamp_running(record)

    def record_terminal_outcome(
            self,
            item: Dict[str, Any],
            pending_key: str,
            status: str,
            reason: str = "",
    ) -> TerminalEvent:
        """记录一条终态（终态写表点的汇合口）。

        不碰待处理表（弹出由 ``_reconcile_pending_state`` 负责）：只做
        三件事——给内存中的记录盖终态戳、往终态历史表追加快照、发终态
        完成事件。``status`` 为旧口径中文终态（``成功``/``失败``）；用户
        主动删除/停止（``sync_monitor=False`` 的路）不是 finalize 终态，
        调用方不要调这里。
        """
        outcome = DONE if str(status or "").strip() == "成功" else FAILED
        stamp_terminal(item, outcome, reason)
        snapshot = copy.deepcopy(item)
        snapshot["pending_key"] = str(pending_key or "")
        self._append_terminal_history(str(pending_key or ""), snapshot)
        event = TerminalEvent(
            pending_key=str(pending_key or ""),
            outcome=outcome,
            status=str(status or ""),
            reason=str(reason or ""),
            record=copy.deepcopy(snapshot),
            emitted_at=time.time(),
        )
        emit_terminal_event(event)
        return event

    def complete(
            self,
            pending_key: str,
            outcome: str,
            reason: str = "",
    ) -> Optional[TerminalEvent]:
        """存储级终态：待处理表弹出 → 终态历史追加 → 发事件。

        供直接驱动终态的调用方（单测/未来 API）用；离线监控不走这里，
        它经 ``_write_terminal_state`` + ``_reconcile_pending_state``
        结算。非法转移（终态记录再终态）返回 None，不改存储。
        """
        outcome = str(outcome or "").strip().lower()
        if outcome not in TERMINAL_STATES:
            raise ValueError(f"终态 outcome 非法：{outcome!r}")
        key = str(pending_key or "")
        with self._lock:
            pending = self.load_pending()
            record = pending.get(key)
            if not isinstance(record, dict):
                return None
            if not can_transition(state_of(record), outcome):
                logger.warning(
                    f"终态转移非法（已终态记录再终态）：{key} "
                    f"{state_of(record)}→{outcome}"
                )
                return None
            pending.pop(key, None)
            self.save_pending(pending)
        status = "成功" if outcome == DONE else "失败"
        return self.record_terminal_outcome(record, key, status, reason)
