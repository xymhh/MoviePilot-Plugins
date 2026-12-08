"""频道监控端口（P5-8：core/subscribe→tg 断环的反转点）。

``core/api/channels.py``、``core/api/tg.py``、``subscribe/engine/postprocess.py``
不再直接 import tg 包，改为读本端口；``tg/monitor.py`` 在 import 时把自己
的 ``get_channel_monitor`` 注册进来、``tg/channels.py`` 在 import 时把
``ChannelStore`` 注册进来（实现与状态仍在 tg 包内，本模块不复制、不持有
任何监控状态与渠道数据）。

未注册时返回 None（fail-open）：调用方按监控/存储不可用处理——
``TgMonitorApi._monitor()`` 明确抛错、``api_channel_scan`` 与终态回写
的 try/except 兜底、``ChannelStore`` 回落到宿主的 ``_channel_store`` 钩子。
生产环境插件根 ``__init__.py:83`` 常驻 import tg，注册一定先于任何一次
读取发生；单测里只读 core/subscribe 路径、不 import tg 的文件拿到 None，
与此前“桩成空”的意图一致。

``TG_CHANNEL_TYPE`` 也以本模块为唯一来源：它是渠道类型常量（不是监控
实现），``tg/channels.py`` 从这里取并重导出，调用方不再为一个字符串
常量 import 整个 tg 包。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

#: TG 监控频道的渠道类型 id（与 channels.json 里的 type 值一致）。
TG_CHANNEL_TYPE = "tg_channel"

_MONITOR_FACTORY: Optional[Callable[[Any], Any]] = None
_CHANNEL_STORE_FACTORY: Optional[Callable[..., Any]] = None


def register_channel_monitor_factory(
    factory: Optional[Callable[[Any], Any]],
) -> None:
    """注册频道监控的唯一来源（tg/monitor.py 在 import 时调用）。

    幂等覆盖：重复注册同一工厂是 no-op 语义的覆盖，不报错；
    传 None 即注销（单测清理用）。
    """
    global _MONITOR_FACTORY
    _MONITOR_FACTORY = factory


def get_channel_monitor(owner: Any) -> Optional[Any]:
    """返回已注册的频道监控实例；未注册时返回 None。"""
    if _MONITOR_FACTORY is None:
        return None
    return _MONITOR_FACTORY(owner)


def register_channel_store_factory(
    factory: Optional[Callable[..., Any]],
) -> None:
    """注册渠道存储的唯一来源（tg/channels.py 在 import 时调用）。

    工厂签名与 ``ChannelStore(data_dir, definitions=None)`` 一致；
    传 None 即注销（单测清理用）。
    """
    global _CHANNEL_STORE_FACTORY
    _CHANNEL_STORE_FACTORY = factory


def create_channel_store(
    data_dir: Path, definitions: Optional[Any] = None,
) -> Optional[Any]:
    """返回已注册的渠道存储实例；未注册时返回 None。"""
    if _CHANNEL_STORE_FACTORY is None:
        return None
    return _CHANNEL_STORE_FACTORY(data_dir, definitions=definitions)
