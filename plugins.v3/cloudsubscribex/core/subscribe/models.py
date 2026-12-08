"""兼容转接：实现已搬到 domain/subscribe/models.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.subscribe.models import。
"""

from ...domain.subscribe.models import (
    MediaCandidate,
    MediaIdentity,
    SubscribeOutcome,
    SubscribeStatus,
    media_identity,
)

__all__ = [
    "MediaCandidate",
    "MediaIdentity",
    "SubscribeOutcome",
    "SubscribeStatus",
    "media_identity",
]
