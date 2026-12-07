"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.pianku.security import (
    time,
    Any,
    Callable,
    Dict,
    List,
    Optional,
    logger,
    BrowserPageSession,
    mount_turnstile_page,
    turnstile_page_token,
    PiankuGateError,
    _GATE_STATUS_JS,
    _GATE_SUBMIT_JS,
    _EXTRACT_ROWS_JS,
    _RESOURCE_STATE_JS,
    PiankuGate,
)

__all__ = [
    "time",
    "Any",
    "Callable",
    "Dict",
    "List",
    "Optional",
    "logger",
    "BrowserPageSession",
    "mount_turnstile_page",
    "turnstile_page_token",
    "PiankuGateError",
    "PiankuGate",
]
