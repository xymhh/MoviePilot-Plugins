"""UI 选项缓存（P5-5：从 core/api/page.py 搬出）。

两个 TTL 缓存与清理函数原来住在 core/api/page.py；
checkin/service.py 的 ``_refresh_account`` 也要清它，导致
checkin→core 一条边。搬到 utils 后 core 与 checkin 读的是同一份对象
（page.py 直接 import 本模块的名字，同一性不变）；本模块只依赖
utils.cache，不碰 core，不产生新环。
"""

from .cache import create_platform_ttl_cache

UI_OPTIONS_CACHE = create_platform_ttl_cache(
    "ui:options", maxsize=16, ttl=2 * 60
)


# 目录选择器结果缓存（对齐 115STRM browse_dir_api：按路径缓存 120 秒）。
# 只缓存成功结果；refresh=true 绕过本缓存并刷新驱动层目录缓存。
# 节流不另做：115 控制面调用已走 DriveRateLimiter（最小间隔 1.5 秒），
# 连点选择器只会命中本缓存，不会把 115 接口打爆。
CLOUD_DIRECTORIES_CACHE = create_platform_ttl_cache(
    "ui:cloud-directories", maxsize=256, ttl=2 * 60
)


def clear_ui_options_cache() -> int:
    """清空 UI 选项与目录选择器两份缓存，返回清空前的条目数。"""
    caches = (
        UI_OPTIONS_CACHE,
        CLOUD_DIRECTORIES_CACHE,
    )
    count = sum(len(list(cache.items())) for cache in caches)
    for cache in caches:
        cache.clear()
    return count
