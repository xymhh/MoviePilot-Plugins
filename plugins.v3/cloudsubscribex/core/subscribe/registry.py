"""兼容转接：实现已搬到 domain/subscribe/registry.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.subscribe.registry import。
"""

from ...domain.subscribe.registry import (
    SubscribeProviderRegistry,
    register,
    registry,
)

__all__ = ["SubscribeProviderRegistry", "register", "registry"]
