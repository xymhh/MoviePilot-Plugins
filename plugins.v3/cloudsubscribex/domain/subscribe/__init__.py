"""自动订阅公共能力（domain 版）。

P5-2：实现从 ``core/subscribe/`` 下移至此（models/provider/registry
三个纯模块）；``core/subscribe/__init__.py`` 只留兼容转接，
``core/subscribe/service.py`` 与 ``seasons.py``（依赖宿主 chain）
仍在原处，本包不含运行时服务。
"""

from .models import (
    MediaCandidate,
    MediaIdentity,
    SubscribeOutcome,
    SubscribeStatus,
    media_identity,
)
from .provider import SubscribeContext, SubscribeProvider
from .registry import SubscribeProviderRegistry, registry

__all__ = [
    "MediaCandidate",
    "MediaIdentity",
    "SubscribeContext",
    "SubscribeOutcome",
    "SubscribeProvider",
    "SubscribeProviderRegistry",
    "SubscribeStatus",
    "media_identity",
    "registry",
]
