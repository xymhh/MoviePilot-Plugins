"""兼容转接：实现已搬到 domain/share_link.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.share_link import。
``_cache`` / ``_cache_lock`` 也一并转出（同一份对象，测试清缓存用）。
"""

from ..domain.share_link import (
    SHORT_LINK_HOSTS,
    _cache,  # noqa: F401 - 测试经本模块清共享短链缓存（同一份对象）
    _cache_lock,  # noqa: F401 - 同上
    canonicalize_share_url,
    is_short_link,
)

__all__ = ["SHORT_LINK_HOSTS", "canonicalize_share_url", "is_short_link"]
