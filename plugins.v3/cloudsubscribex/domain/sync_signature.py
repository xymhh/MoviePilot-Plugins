"""同步签名不一致状态（P5-8：tg→core 断环，随服务层下移）。

1.7.114：热升级后「调用方是新的、已加载的执行层还是旧的」，参数被裁剪掉
就意味着这一轮跑的仍是旧代码。留个痕迹让界面提示重启，而不是静默降级。

状态本体原在 ``core/services/sync.py``，唯一读者是 ``tg/monitor.py`` 的
``status()``（供 /tg/status 提示重启）；状态只是标准库 dict + 时间戳，
不依赖宿主，整块下移 domain，``core/services/sync.py`` 只留重导出
（对象同一：读写双方必须看见同一个 dict，不能复制）。
"""

from __future__ import annotations

import time
from typing import Any, Dict, List

_SIGNATURE_MISMATCH: Dict[str, Any] = {"count": 0, "dropped": [], "at": 0}


def sync_signature_mismatch() -> Dict[str, Any]:
    """返回签名不一致的累计情况（供 /tg/status 提示重启）。"""
    return dict(_SIGNATURE_MISMATCH)


def _record_signature_mismatch(dropped: List[str]) -> None:
    _SIGNATURE_MISMATCH["count"] = int(_SIGNATURE_MISMATCH.get("count") or 0) + 1
    _SIGNATURE_MISMATCH["dropped"] = sorted(dropped)[:6]
    _SIGNATURE_MISMATCH["at"] = int(time.time())
