# __init__.py —— 115 本地上传业务包入口：UploadService 外观。
"""115 本地上传业务包（重构阶段 B）。

``UploadService``：协议适配（``LocalUploadOperations`` 的 bool 形态）
+ dict 形态 ``upload`` + 全局文件级上传队列；上传引擎走阶段 A 的
``driver-p115``（p115oss 首选 → oss2 备选，分片默认 64MB，上传后校验）。
"""

from __future__ import annotations

from .service import DRIVER_NOT_READY, UploadService

__all__ = ["UploadService", "DRIVER_NOT_READY"]
