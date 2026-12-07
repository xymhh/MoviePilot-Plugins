"""兼容转接：实现已在 P2 第 3 步搬到 library/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 library import。
"""

from ...library.media_resolve import (
    Any,
    MediaType,
    MetaInfo,
    _UNSET,
    build_recognition_meta,
    recognize_media,
    recognize_once,
)
