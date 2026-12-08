"""兼容转接：实现已搬到 domain/subscribe/provider.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.subscribe.provider import。
"""

from ...domain.subscribe.provider import (
    RankingProvider,
    SubscribeContext,
    SubscribeProvider,
    ranking_scan_limit,
)

__all__ = [
    "RankingProvider",
    "SubscribeContext",
    "SubscribeProvider",
    "ranking_scan_limit",
]
