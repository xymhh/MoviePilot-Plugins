"""dev.32 115 网盘树遍历（唯一选型：CSX 驱动抽象 DIRECTORY_READ）。

选型说明（任务书 2.3）：走 ``CloudDriveCapability.DIRECTORY_READ``，
经 provider.require 获取目录服务，再调用 ``resolve_directory`` /
``list_directory``（p115 驱动内部已用 p115client 完成分页），
而不是在 strm2 里直接 import/调用 p115client。
理由：与 CSX 驱动体系一致、不引入新的直接依赖，测试可用驱动替身覆盖；
递归在本模块实现（栈式 DFS），因此任意深度含 ``Season N/`` 都可见。
不绕过驱动直连 p115client。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Mapping, Set, Tuple

from ..domain.cloud import CloudDriveCapability, native_dict

from .scope import excluded_directory

logger = logging.getLogger(__name__)

__all__ = [
    "FileEntry",
    "PanTreeScanError",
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


class PanTreeScanError(RuntimeError):
    """远端树未完整读取；已产出的节点可生成，但不能作为清理基线。"""

    def __init__(self, errors: List[Dict[str, str]]) -> None:
        self.errors = [dict(error) for error in errors]
        super().__init__("; ".join(
            f"{error['operation']} {error['path']}: {error['message']}"
            for error in self.errors
        ))


def _scan_error(operation: str, path: str, message: Any) -> PanTreeScanError:
    return PanTreeScanError([{
        "operation": operation, "path": path, "message": str(message),
    }])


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


def _resolve(provider: Any, path: str, *, create: bool = False) -> str:
    """路径 → 已确认的目录 ID；根不存在也不能证明本地镜像应为空。"""
    resolve = getattr(provider, "resolve_directory", None)
    if not callable(resolve):
        raise _scan_error("resolve", path, "resolve_directory unavailable")
    try:
        try:
            result = resolve(path, create=create)
        except TypeError:
            result = resolve(path)
        if isinstance(result, Mapping):
            if result.get("error") or not result.get("checked", True):
                raise ValueError(result.get("error") or "directory lookup unchecked")
            dir_id = result.get("dir_id", result.get("directory_id"))
        else:
            if not getattr(result, "checked", False):
                raise ValueError("directory lookup unchecked")
            dir_id = getattr(result, "directory_id", None)
        if dir_id is None or str(dir_id).strip() in ("", "-1"):
            raise ValueError("directory not found")
        if path != '/' and str(dir_id).strip() == '0':
            raise ValueError('non-root directory resolved to drive root')
        return str(dir_id)
    except Exception as error:  # noqa: BLE001 - 解析失败不能等同于空目录
        raise _scan_error("resolve", path, error) from error


def _list(provider: Any, dir_id: str, path: str) -> List[Any]:
    """列目录；仅成功的空列表（或 checked=True 的空 files）表示空目录。"""
    list_directory = getattr(provider, "list_directory", None)
    if not callable(list_directory):
        raise _scan_error("list", path, "list_directory unavailable")
    try:
        items = list_directory(dir_id)
        if isinstance(items, Mapping):
            if not items.get("checked", False) or items.get("error"):
                raise ValueError(items.get("error") or "directory listing unchecked")
            items = items.get("files")
        elif hasattr(items, "checked"):
            if not items.checked:
                raise ValueError("directory listing unchecked")
            items = getattr(items, "files", None)
        if items is None or isinstance(items, (str, bytes, Mapping)):
            raise ValueError("invalid directory listing")
        # 分页/惰性迭代器可能在消费时失败，也必须纳入不完整扫描。
        return list(items)
    except Exception as error:  # noqa: BLE001 - 单目录失败不影响其余可见子树
        raise _scan_error("list", path, error) from error


def iter_media_tree(
        root_path: str,
        provider: Any,
        *,
        max_depth: int = MAX_DEPTH,
        with_ancestors: bool = True,
        refresh: bool = False,
) -> Iterator[FileEntry]:
    """递归迭代 115 媒体树，产出相对 ``root_path`` 的 ``FileEntry``。

    ``with_ancestors=False`` 时只产出文件（PSH ``iter_files_skim`` 的
    ``with_ancestors`` 同款开关）；默认 True 同时产出目录节点，供
    remove_unless 的空目录判定使用。栈式 DFS 保证任意深度可见。
    失败子树继续扫描其余可见节点，穷尽后抛 ``PanTreeScanError``；
    仅自然结束才能作为完整树（包括真正空目录）。
    """
    root = str(root_path or "/").replace("\\", "/") or "/"
    if not root.startswith("/"):
        root = "/" + root
    root = root.rstrip("/") or "/"
    if excluded_directory(root):
        raise _scan_error("scope", root, "excluded media root")
    if provider is None or not _provider_capable(provider):
        raise _scan_error("capability", root, "DIRECTORY_READ unavailable")
    require = getattr(provider, "require", None)
    if callable(require):
        try:
            provider = require(CloudDriveCapability.DIRECTORY_READ)
        except Exception as error:  # noqa: BLE001 - 能力容器解包失败不能当空树
            raise _scan_error("capability", root, error) from error
    if refresh:
        clear = getattr(provider, 'refresh_directories', None)
        if callable(clear):
            clear()
    root_id = _resolve(provider, root)
    stack: List[Tuple[str, str, str, int]] = [(root_id, root, "", 0)]
    limit = max(0, int(max_depth or 0))
    errors: List[Dict[str, str]] = []
    visited: Set[str] = set()
    while stack:
        dir_id, dir_path, relative_dir, depth = stack.pop()
        if limit and depth > limit:
            errors.extend(_scan_error("depth", dir_path, f"maximum depth {limit} exceeded").errors)
            continue
        if dir_id in visited:
            errors.extend(_scan_error("cycle", dir_path, f"duplicate directory id {dir_id}").errors)
            continue
        visited.add(dir_id)
        try:
            children = _list(provider, dir_id, dir_path)
        except PanTreeScanError as error:
            errors.extend(error.errors)
            continue
        # 逆序入栈 → 保持 115 列目录的原始顺序（PSH 迭代顺序）
        for raw in reversed(children):
            try:
                entry = FileEntry.from_mapping(
                    raw, parent_path=relative_dir, parent_id=dir_id, root_path=root,
                )
                if not entry.name:
                    raise ValueError("directory entry has no name")
                if excluded_directory(entry.path) or (entry.is_dir and excluded_directory(entry.name)):
                    continue
                if entry.is_dir and entry.id.strip() in ("", "-1", "0"):
                    raise ValueError("directory entry has no valid id")
            except Exception as error:  # noqa: BLE001 - 坏条目同样意味着树不完整
                errors.extend(_scan_error("entry", dir_path, error).errors)
                continue
            if entry.is_dir:
                if with_ancestors:
                    yield entry
                child_relative = f"{relative_dir}/{entry.name}".strip("/")
                stack.append((entry.id, f"{dir_path.rstrip('/')}/{entry.name}", child_relative, depth + 1))
            else:
                yield entry
    if errors:
        raise PanTreeScanError(errors)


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
