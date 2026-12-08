"""兼容转接：实现已搬到 domain/tg_quality.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.tg_quality import。
"""

from ..domain.tg_quality import (
    DEFAULT_CODEC_ORDER,
    DEFAULT_HDR_ORDER,
    DEFAULT_RESOLUTION_ORDER,
    normalize_quality_preferences,
    parse_quality,
)

__all__ = [
    "DEFAULT_CODEC_ORDER",
    "DEFAULT_HDR_ORDER",
    "DEFAULT_RESOLUTION_ORDER",
    "normalize_quality_preferences",
    "parse_quality",
]
