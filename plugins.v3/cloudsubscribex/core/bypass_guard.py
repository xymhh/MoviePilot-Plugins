"""兼容转接：实现已搬到 domain/bypass_guard.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.bypass_guard import。
"""

from ..domain.bypass_guard import BYPASS_LABELS, BypassGuard, bypass_guard

__all__ = ["BYPASS_LABELS", "BypassGuard", "bypass_guard"]
