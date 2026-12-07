"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ..search_core.cloudflare import (
    BrowserPageSession,
    DEFAULT_BROWSER_IDLE_SECONDS,
    browser_idle_seconds,
    park_page,
)

__all__ = [
    "BrowserPageSession",
    "DEFAULT_BROWSER_IDLE_SECONDS",
    "browser_idle_seconds",
    "park_page",
]
