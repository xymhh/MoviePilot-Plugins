"""兼容转接：实现已在 P2 第 3 步搬到 library/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 library import。
"""

from ..library.recognize import (
    Any,
    MediaType,
    Optional,
    PackagePlan,
    __all__,
    annotations,
    build_recognition_meta,
    logger,
    logging,
    recognize_once,
    recognize_package,
)
