"""搜索源定义读取端口（P5-8：tg→search_core 断环的反转点）。

``tg/channels.py`` 不再直接 import ``search_core.scanner``，改为读本端口；
``search_core/scanner.py`` 在 import 时把
``SearchSourceRegistry.get_definitions`` 注册进来（发现逻辑与缓存仍在
search_core，本模块不复制、不持有任何定义数据；注册的即带懒发现的
``get_definitions``，首次读取时才扫目录，与此前语义一致）。

未注册时返回 []（fail-open：ChannelStore 建 tg_channel 不走注册表；
搜索渠道建项时查不到定义报 ValueError，与此前“注册表为空”的行为一致）。
生产环境插件根常驻 import search_core.scanner（core/api/channels.py
顶层即引它），注册一定先于任何一次渠道读取发生。
"""

from __future__ import annotations

from typing import Any, Callable, List, Optional

_DEFINITIONS_PROVIDER: Optional[Callable[[], List[Any]]] = None


def register_search_source_definitions_provider(
    provider: Optional[Callable[[], List[Any]]],
) -> None:
    """注册搜索源定义的唯一来源（search_core/scanner.py 在 import 时调用）。

    幂等覆盖：重复注册同一提供方是 no-op 语义的覆盖，不报错；
    传 None 即注销（单测清理用）。
    """
    global _DEFINITIONS_PROVIDER
    _DEFINITIONS_PROVIDER = provider


def get_search_source_definitions() -> List[Any]:
    """返回已注册的搜索源定义列表（按 order 排序）；未注册时返回 []。"""
    if _DEFINITIONS_PROVIDER is None:
        return []
    return _DEFINITIONS_PROVIDER()
