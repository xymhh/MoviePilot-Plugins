"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.dian115.security import (
    base64,
    time,
    Any,
    Optional,
    BrowserPageSession,
    mint_turnstile_token,
    mount_turnstile_page,
    _KEY_VERSION,
    _KEY_MASK,
    Dian115Turnstile,
    encode_resource_key,
    resource_path,
    share_path,
    turnstile_token,
)

__all__ = [
    "base64",
    "time",
    "Any",
    "Optional",
    "BrowserPageSession",
    "mint_turnstile_token",
    "mount_turnstile_page",
    "Dian115Turnstile",
    "encode_resource_key",
    "resource_path",
    "share_path",
    "turnstile_token",
]
