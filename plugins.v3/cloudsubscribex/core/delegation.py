"""兼容转接：实现已在 P2 第 0 步搬到 domain/delegation.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.delegation import。
"""

from ..domain.delegation import OwnerDelegator, get_component, resolve_component

__all__ = ["OwnerDelegator", "get_component", "resolve_component"]
