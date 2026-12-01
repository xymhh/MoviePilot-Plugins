"""夸克下载器：分享链接解析 + 下载到本地。

重构阶段 B：夸克不是驱动，只是一个下载器（Howard 2026-12-01 12:17
纠正）。本模块不复制 ``drive/quark`` 的实现，直接委托现成能力：

- 解析分享链接 → ``drive/quark/share.py`` 的
  ``QuarkShareService.list_share_files``（分享里有多个文件时取第一个）；
- 下载到本地 → ``drive/quark/files.py`` 的
  ``QuarkFileService.download_file``（内部就是 ``HttpFileDownloadService``
  分片并发下载 + 直链失效自动刷新）。

两个委托对象都由插件壳在构造 ``TransferService`` 时从夸克提供方取
（``FILE_DOWNLOAD`` / ``SHARE_TRANSFER`` 能力），本模块不碰注册表；
夸克未配置（对象为空）时方法直接报明确错误，不静默失败。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..core.cloud import CloudFile
from .base import FileInfo, normalize_file_info

logger = logging.getLogger(__name__)

__all__ = ["QuarkDownloader"]


class QuarkDownloader:
    """夸克来源下载器（实现 ``Downloader`` 协议）。

    构造参数：

    - ``files``：夸克文件服务（``QuarkFileService``，提供
      ``download_file``）；为空时下载不可用。
    - ``share``：夸克分享服务（``QuarkShareService``，提供
      ``list_share_files``）；为空时解析分享链接不可用。
    - ``download_threads``：下载分片并发（默认 5）。
    """

    def __init__(
        self,
        files: Any = None,
        share: Any = None,
        download_threads: int = 5,
    ) -> None:
        self._files = files
        self._share = share
        self._download_threads = max(1, min(int(download_threads or 5), 64))

    # -- 协议：解析 --

    def resolve(self, share_url: str) -> FileInfo:
        """解析夸克分享链接，返回第一个文件的文件信息。"""
        files = self.resolve_many(share_url)
        if not files:
            raise RuntimeError(f"夸克分享中没有可下载的文件：{share_url}")
        return files[0]

    def resolve_many(self, share_url: str) -> List[FileInfo]:
        """解析夸克分享链接，返回全部文件的文件信息。"""
        share_url = str(share_url or "").strip()
        if not share_url:
            raise RuntimeError("夸克分享链接为空")
        if self._share is None:
            raise RuntimeError("夸克分享解析未就绪：夸克账号未配置")
        items = self._share.list_share_files(share_url)
        result: List[FileInfo] = []
        for item in items or []:
            info = normalize_file_info(item)
            is_dir = (
                item.get("is_dir") if isinstance(item, dict)
                else getattr(item, "is_directory", False)
            )
            if is_dir:
                continue
            if not info.get("id") or not info.get("name"):
                continue
            result.append(info)
        return result

    # -- 协议：下载 --

    def download(
        self,
        file_info: Any,
        dest_dir: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> str:
        """把夸克文件下载到 ``dest_dir``，返回本地完整路径。"""
        if self._files is None:
            raise RuntimeError("夸克下载未就绪：夸克账号未配置")
        info = normalize_file_info(file_info)
        name = str(info.get("name") or "").strip().replace("/", "_").replace("\\", "_")
        if not name:
            raise RuntimeError("夸克下载失败：文件名为空")
        if not str(info.get("id") or "").strip():
            raise RuntimeError("夸克下载失败：文件 ID 为空")
        dest = Path(str(dest_dir or "/downloads")) / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        source = CloudFile(
            id=str(info["id"]),
            name=name,
            is_directory=False,
            size=int(info.get("size") or 0),
            sha1=str(info.get("sha1") or ""),
            md5=str(info.get("md5") or ""),
        )
        return str(self._files.download_file(
            source, str(dest), progress_callback, None,
            preserve_partial=True,
            download_threads=self._download_threads,
        ))
