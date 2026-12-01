"""下载器协议：来源网盘（夸克等）→ 本地文件。

重构阶段 B（Howard 2026-12-01 12:17 纠正）：只有 115 是驱动；夸克
等来源不是驱动，只是一个下载器——用 cookie 解析分享链接、下载到
本地，再经 ``driver-p115`` 上传到 115。本协议就是“来源 = 下载器”
的契约：只管“解析出文件 + 下载到本地”，不碰 115、不注册存储接口。

文件信息形态：``resolve`` 返回 dict（``id`` / ``name`` / ``size`` /
``sha1`` / ``md5``，其余字段原样保留）；``download`` 接受 dict 或
``CloudFile``，两者都按属性/键取值。
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Protocol, runtime_checkable

__all__ = ["Downloader", "FileInfo", "normalize_file_info"]


#: ``resolve`` 返回 / ``download`` 接受的文件信息。
FileInfo = Dict[str, Any]


def normalize_file_info(file_info: Any) -> Dict[str, Any]:
    """把 dict 或 CloudFile 归一化为 dict（键缺失时为空串/0）。"""
    if isinstance(file_info, dict):
        raw = file_info
        getter = raw.get
    else:
        getter = lambda key, default=None: getattr(file_info, key, default)  # noqa: E731
        raw = {}
    info: Dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    info.setdefault("id", str(getter("id") or ""))
    info.setdefault("name", str(getter("name") or ""))
    try:
        info.setdefault("size", int(getter("size") or 0))
    except (TypeError, ValueError):
        info["size"] = 0
    info.setdefault("sha1", str(getter("sha1") or ""))
    info.setdefault("md5", str(getter("md5") or ""))
    return info


@runtime_checkable
class Downloader(Protocol):
    """来源下载器：解析分享链接 → 下载到本地目录。"""

    def resolve(self, share_url: str) -> FileInfo:
        """解析分享链接，返回第一个文件的文件信息。

        分享里有多个文件时返回第一个（调用方要指定文件时先用
        ``resolve_many`` 或直接传 ``file_info``）。解析失败抛错。
        """
        ...

    def download(
        self,
        file_info: Any,
        dest_dir: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> str:
        """把 ``file_info`` 下载到 ``dest_dir``，返回本地完整路径。"""
        ...
