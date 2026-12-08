"""来源下载器包：只有 115 是驱动，夸克等来源只是下载器。

- ``download``：HTTP 分片并发下载引擎（原 ``core/transfer.py`` 的
  ``HttpFileDownloadService``，原样搬运）。
- ``base``：``Downloader`` 协议（解析分享链接 + 下载到本地）。
- ``quark``：``QuarkDownloader``（先只做夸克；其余来源后续按同一
  协议加，不建驱动类、不注册存储接口）。
- ``aria2``：内置 aria2 下载引擎（原 ``core/aria2``，P5-7 搬入
  downloader；``HttpFileDownloadService`` 启用后委派给它）。
"""

from .base import Downloader, FileInfo, normalize_file_info
from .quark import QuarkDownloader

__all__ = ["Downloader", "FileInfo", "normalize_file_info", "QuarkDownloader"]
