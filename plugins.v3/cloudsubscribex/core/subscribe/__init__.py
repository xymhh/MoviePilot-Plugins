"""自动订阅公共能力。

P5-2：models/provider/registry 已搬到 ``domain/subscribe/``，这里只留
兼容转接；``AutoSubscribeService``（依赖宿主 chain）仍在 ``.service``。
"""

from ...domain.subscribe.models import (
    MediaCandidate,
    MediaIdentity,
    SubscribeOutcome,
    SubscribeStatus,
    media_identity,
)
from ...domain.subscribe.provider import SubscribeContext, SubscribeProvider
from ...domain.subscribe.registry import SubscribeProviderRegistry, registry
from .service import AutoSubscribeService

__all__ = [
    "AutoSubscribeService",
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
