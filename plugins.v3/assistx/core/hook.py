"""助手 X 的 MP 搜索接管安装器（可精确恢复的 monkeypatch）。

优先使用插件的 ``get_module()`` 合同（MP v3 调度器按此声明搜索/下载方法）；
当宿主不支持模块注册时，退而包装 ``app.chain.search.SearchChain.search_torrents``。
只包装本插件装上的方法，用 ``__assistx_owner__`` 标记防重复安装，stop 时精确恢复。
"""

from __future__ import annotations

import logging
from functools import wraps
from typing import Any, Callable, Dict, List, Optional

try:
    from app.log import logger
except ImportError:
    logger = logging.getLogger(__name__)

__all__ = ["install_search_takeover", "restore_search_takeover", "is_installed"]

OWNER_MARK = "__assistx_owner__"
# 安装记录：类 → {方法名: 原始未包装函数}；只由本模块管理，避免误伤其它插件
_INSTALLED: Dict[type, Dict[str, Callable]] = {}


def _search_chain_candidates() -> List[type]:
    """定位可接管的 SearchChain 类（兼容 v2/v3 导入路径）。"""
    candidates: List[type] = []
    for module_name in ("app.chain.search", "app.chain"):
        try:
            module = __import__(module_name, fromlist=["SearchChain"])
        except Exception:  # noqa: BLE001 - 宿主未提供该模块
            continue
        chain = getattr(module, "SearchChain", None)
        if isinstance(chain, type) and callable(getattr(chain, "search_torrents", None)):
            candidates.append(chain)
    return candidates


def is_installed() -> bool:
    return bool(_INSTALLED)


def install_search_takeover(plugin: Any) -> List[str]:
    """安装搜索接管，返回实际包装的方法标签列表（重复调用无副作用）。"""
    installed: List[str] = []
    for chain in _search_chain_candidates():
        records = _INSTALLED.setdefault(chain, {})
        current = getattr(chain, "search_torrents", None)
        if not callable(current):
            continue
        # 已是本插件包装 → 跳过；是别的插件包装 → 也跳过，绝不误伤
        if getattr(current, OWNER_MARK, None) is plugin:
            installed.append(f"{chain.__name__}.search_torrents")
            continue
        if getattr(current, OWNER_MARK, None) is not None:
            logger.info("助手X 搜索接管跳过：SearchChain.search_torrents 已由其它模块接管")
            continue

        def make_wrapper(original: Callable, owner: Any) -> Callable:
            @wraps(original)
            def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
                try:
                    result = owner.search_torrents(*args, **kwargs)
                except Exception as error:  # noqa: BLE001 - 插件失败时回退原生搜索
                    logger.debug(f"助手X 搜索接管失败，回退原生搜索：{error}")
                    result = None
                if result:
                    return result
                return original(self, *args, **kwargs)

            wrapper.__assistx_owner__ = owner
            wrapper.__assistx_original__ = original
            return wrapper

        records.setdefault("search_torrents", current)
        setattr(chain, "search_torrents", make_wrapper(current, plugin))
        installed.append(f"{chain.__name__}.search_torrents")
    if installed:
        logger.info(f"助手X 搜索接管已安装：{', '.join(installed)}")
    return installed


def restore_search_takeover(plugin: Any = None) -> List[str]:
    """只恢复本插件装上的包装，返回已恢复的方法标签列表。"""
    restored: List[str] = []
    for chain, records in list(_INSTALLED.items()):
        for name, original in list(records.items()):
            current = getattr(chain, name, None)
            owner = getattr(current, OWNER_MARK, None)
            if owner is not None and plugin is not None and owner is not plugin:
                continue  # 别人的包装，不碰也不清除记录
            if current is not original:
                setattr(chain, name, original)
            records.pop(name, None)
            restored.append(f"{chain.__name__}.{name}")
    for chain in list(_INSTALLED):
        if not _INSTALLED[chain]:
            _INSTALLED.pop(chain, None)
    if restored:
        logger.info(f"助手X 搜索接管已恢复：{', '.join(restored)}")
    return restored
