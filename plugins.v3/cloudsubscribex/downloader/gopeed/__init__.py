"""Gopeed 外部下载器（宿主机 Gopeed + 夸克扩展，HTTP API 调度）。

- 第 1 步：``client.py`` 的 ``GopeedClient``（解析 / 建任务 / 轮询）。
- 第 3 步：下载服务与装配接线（未做，见任务书）。
"""

from __future__ import annotations

from .client import (
    DEFAULT_CONNECTIONS,
    GopeedClient,
    GopeedError,
    GopeedStopped,
    expected_landed_path,
)

__all__ = [
    "DEFAULT_CONNECTIONS",
    "GopeedClient",
    "GopeedError",
    "GopeedStopped",
    "expected_landed_path",
]
