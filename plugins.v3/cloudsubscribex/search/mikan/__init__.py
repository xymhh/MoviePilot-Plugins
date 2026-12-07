"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.mikan import (
    MikanClient,
    MikanClientError,
    MikanSearchService,
    filter_fansubs,
    release_episodes,
    release_matches,
)

__all__ = [
    "MikanClient",
    "MikanClientError",
    "MikanSearchService",
    "filter_fansubs",
    "release_episodes",
    "release_matches",
]
