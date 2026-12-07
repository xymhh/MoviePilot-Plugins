"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.dian115 import (
    Dian115Client,
    Dian115Error,
    Dian115ResourceService,
    encode_resource_key,
    resource_path,
    share_path,
    Dian115SearchService,
)

__all__ = [
    "Dian115Client",
    "Dian115Error",
    "Dian115ResourceService",
    "encode_resource_key",
    "resource_path",
    "share_path",
    "Dian115SearchService",
]
