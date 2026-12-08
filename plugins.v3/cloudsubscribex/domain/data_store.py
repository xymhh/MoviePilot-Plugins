"""宿主数据存储端口（P5-8：tg→core 断环的反转点）。

``tg/monitor.py`` 的状态库回落（owner 没有 ``_get_data_store`` 时）
不再直接 import ``core.storage.CloudSubscribeDataStore``（宿主 DB
适配器，不能搬进 domain），改为读本端口；``core/storage.py`` 在
import 时把 ``CloudSubscribeDataStore`` 注册进来（类本身仍在 core，
本模块不复制、不持有任何数据库状态）。

未注册时返回 None：调用方退到本地 JSON 兜底（与此前“库不可用就
兜底”的降级一致）。生产环境插件根常驻 import core.storage，
注册一定先于任何一次回落发生。
"""

from __future__ import annotations

from typing import Any, Callable, Optional

_DATA_STORE_FACTORY: Optional[Callable[[Any], Any]] = None


def register_data_store_factory(
    factory: Optional[Callable[[Any], Any]],
) -> None:
    """注册数据存储的唯一来源（core/storage.py 在 import 时调用）。

    工厂签名与 ``CloudSubscribeDataStore(owner)`` 一致；
    传 None 即注销（单测清理用）。
    """
    global _DATA_STORE_FACTORY
    _DATA_STORE_FACTORY = factory


def create_data_store(owner: Any) -> Optional[Any]:
    """返回已注册的数据存储实例；未注册时返回 None。"""
    if _DATA_STORE_FACTORY is None:
        return None
    return _DATA_STORE_FACTORY(owner)
