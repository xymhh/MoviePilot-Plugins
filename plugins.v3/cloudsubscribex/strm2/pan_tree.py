"""dev.32 115 网盘树遍历（唯一选型：CSX 驱动抽象 DIRECTORY_READ）。

选型说明（任务书 2.3）：走 ``CloudDriveCapability.DIRECTORY_READ``，
即 provider 的 ``resolve_directory`` / ``list_directory``（p115 驱动内部
已用 p115client 完成分页），而不是在 strm2 里直接 import/调用 p115client。
理由：与 CSX 驱动体系一致、不引入新的直接依赖，测试可用驱动替身覆盖；
递归在本模块实现（栈式 DFS），因此任意深度含 ``Season N/`` 都可见。
不绕过驱动直连 p115client。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Mapping, Optional, Tuple

from ..domain.cloud import CloudDriveCapability, native_dict

logger = logging.getLogger(__name__)

__all__ = [
    "FileEntry",
    "iter_media_tree",
    "iter_pan_tree",
    "pan_tree_entries",
]

#: 深度防御上限：PSH 原版递归无上限，这里仅防止配置错导致死循环；
#: 115 影视库实际远小于该值。0 表示不限制。
MAX_DEPTH = 64


@dataclass(frozen=True)
class FileEntry:
    """115 树节点（PSH ``FileEntry`` 的 CSX 等价形状）。

    ``path`` 是相对 ``root_path`` 的 POSIX 路径（含文件名，不含前导 /）。
    """
    id: str
    parent_id: str
    name: str
    path: str
    is_dir: bool
    size: int = 0
    pickcode: str = ""
    sha1: str = ""
    modify_time: str = ""

    @classmethod
    def from_mapping(
            cls,
            raw: Mapping[str, Any],
            *,
            parent_path: str = "",
            parent_id: str = "",
            root_path: str = "/",
    ) -> "FileEntry":
        data = native_dict(raw)
        name = str(data.get("name") or "").strip()
        relative = data.get("path")
        if relative:
            rel_text = str(relative).replace("\\", "/").strip("/")
            root_text = str(root_path or "/").replace("\\", "/").strip("/")
            if root_text and rel_text.startswith(root_text.rstrip("/") + "/"):
                rel_text = rel_text[len(root_text.rstrip("/")) + 1:].strip("/")
        else:
            rel_text = f"{parent_path.strip('/')}/{name}".strip("/") if parent_path.strip("/") else name
        pickcode = data.get("pickcode") or data.get("pc") or ""
        playback = data.get("playback_values")
        if not pickcode and isinstance(playback, Mapping):
            pickcode = playback.get("pickcode") or playback.get("pc") or ""
        raw_parent = data.get("parent_id")
        return cls(
            id=str(data.get("id") or data.get("fileid") or data.get("cid") or ""),
            parent_id=str(parent_id if raw_parent is None else raw_parent),
            name=name,
            path=rel_text,
            is_dir=bool(data.get("is_dir") or data.get("is_directory")),
            size=int(data.get("size") or 0),
            pickcode=str(pickcode or ""),
            sha1=str(data.get("sha1") or ""),
            modify_time=str(data.get("modify_time") or ""),
        )

    def as_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id, "parent_id": self.parent_id, "name": self.name,
            "path": self.path, "is_dir": self.is_dir, "size": self.size,
            "pickcode": self.pickcode, "sha1": self.sha1,
        }


def _provider_capable(provider: Any) -> bool:
    """只认显式支持 DIRECTORY_READ 的驱动（测试替身可用 supports）。"""
    supports = getattr(provider, "supports", None)
    if not callable(supports):
        # mock/轻量 provider 未实现 supports，但给了 resolve/list 即可用
        return callable(getattr(provider, "resolve_directory", None)) and callable(
            getattr(provider, "list_directory", None)
        )
    try:
        return bool(supports(CloudDriveCapability.DIRECTORY_READ))
    except Exception as error:  # noqa: BLE001 - 探测失败按不可用走
        logger.debug(f"DIRECTORY_READ 能力探测失败：{error}", exc_info=True)
        return False


def _resolve(provider: Any, path: str, *, create: bool = False) -> Optional[str]:
    """路径 → 目录 ID；None 表示未查到（与失败区分由 provider 负责）。"""
    resolve = getattr(provider, "resolve_directory", None)
    if not callable(resolve):
        return None
    try:
        result = resolve(path, create=create)
    except TypeError:
        result = resolve(path)
    except Exception as error:  # noqa: BLE001 - 列目录失败记日志后停该子树
        logger.warning(f"STRM2 目录解析失败：{path}：{error}")
        return None
    if isinstance(result, Mapping):
        return None if result.get("dir_id") is None else str(result["dir_id"])
    checked = getattr(result, "checked", result is not None)
    dir_id = getattr(result, "directory_id", None)
    return str(dir_id) if checked and dir_id is not None else None


def _list(provider: Any, dir_id: str, path: str) -> Optional[List[Any]]:
    """列目录；返回 None 表示读取失败（与空目录区分）。"""
    list_directory = getattr(provider, "list_directory", None)
    if not callable(list_directory):
        return None
    try:
        items = list_directory(dir_id)
    except Exception as error:  # noqa: BLE001 - 单目录失败不影响整棵树其余部分
        logger.warning(f"STRM2 列目录失败：{path} (cid={dir_id})：{error}")
        return None
    if items is None:
        return None
    if hasattr(items, "checked"):
        if not getattr(items, "checked", False):
            return None
        items = getattr(items, "files", ())
    return list(items)


def iter_media_tree(
        root_path: str,
        provider: Any,
        *,
        max_depth: int = MAX_DEPTH,
        with_ancestors: bool = True,
) -> Iterator[FileEntry]:
    """递归迭代 115 媒体树，产出相对 ``root_path`` 的 ``FileEntry``。

    ``with_ancestors=False`` 时只产出文件（PSH ``iter_files_skim`` 的
    ``with_ancestors`` 同款开关）；默认 True 同时产出目录节点，供
    remove_unless 的空目录判定使用。栈式 DFS 保证任意深度可见。
    """
    if provider is None or not _provider_capable(provider):
        return
    root = str(root_path or "/").replace("\\", "/") or "/"
    if not root.startswith("/"):
        root = "/" + root
    root = root.rstrip("/") or "/"
    root_id = _resolve(provider, root)
    if root_id is None:
        logger.warning(f"STRM2 网盘媒体根不存在：{root}")
        return
    stack: List[Tuple[str, str, str, int]] = [(root_id, root, "", 0)]
    limit = max(0, int(max_depth or 0))
    while stack:
        dir_id, dir_path, relative_dir, depth = stack.pop()
        if limit and depth > limit:
            logger.warning(f"STRM2 目录超过最大深度 {limit}，跳过：{dir_path}")
            continue
        children = _list(provider, dir_id, dir_path)
        if children is None:
            continue
        # 逆序入栈 → 保持 115 列目录的原始顺序（PSH 迭代顺序）
        for raw in reversed(children):
            entry = FileEntry.from_mapping(
                raw, parent_path=relative_dir, parent_id=dir_id, root_path=root,
            )
            if not entry.name:
                continue
            if entry.is_dir:
                if with_ancestors:
                    yield entry
                child_relative = f"{relative_dir}/{entry.name}".strip("/")
                stack.append((entry.id, f"{dir_path.rstrip('/')}/{entry.name}", child_relative, depth + 1))
            else:
                yield entry


def iter_pan_tree(root_path: str, provider: Any, **kwargs: Any) -> Iterator[FileEntry]:
    """``iter_media_tree`` 的别名（保留 PSH 术语）。"""
    yield from iter_media_tree(root_path, provider, **kwargs)


def pan_tree_entries(
        root_path: str,
        provider: Any,
        *,
        include_dirs: bool = False,
        **kwargs: Any,
) -> Dict[str, FileEntry]:
    """构建 ``{相对路径: FileEntry}`` 的网盘树（PSH ``__generate_pan_tree``）。"""
    entries: Dict[str, FileEntry] = {}
    for entry in iter_media_tree(root_path, provider, **kwargs):
        if entry.is_dir and not include_dirs:
            continue
        entries[entry.path] = entry
    return entries
