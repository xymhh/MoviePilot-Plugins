"""dev.32 本地 STRM 镜像树扫描（mirror PSH ``LocalTree``）。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set


from .scope import excluded_directory

logger = logging.getLogger(__name__)

__all__ = ["LocalEntry", "LocalTree", "scan_local_tree"]


@dataclass(frozen=True)
class LocalEntry:
    """本地树节点：相对镜像根路径 + 实际路径 + 修改时间。"""
    relative: str
    path: Path
    is_dir: bool
    size: int = 0
    mtime_ns: int = 0
    content: str = ""


class LocalTree:
    """本地镜像树的轻量表示（只关心相对路径集合与文件元数据）。"""

    def __init__(self, root: Any, entries: Optional[Mapping[str, LocalEntry]] = None) -> None:
        self.root = Path(str(root or "")).expanduser()
        self.entries: Dict[str, LocalEntry] = dict(entries or {})

    @classmethod
    def scan(
            cls,
            root: Any,
            *,
            strm_only: bool = True,
            read_content: bool = False,
            max_depth: int = 64,
    ) -> "LocalTree":
        return scan_local_tree(
            root, strm_only=strm_only, read_content=read_content, max_depth=max_depth
        )

    def paths(self) -> Set[str]:
        return set(self.entries)

    def get(self, relative: str) -> Optional[LocalEntry]:
        return self.entries.get(str(relative or "").strip("/"))

    def __contains__(self, relative: str) -> bool:
        return str(relative or "").strip("/") in self.entries

    def __len__(self) -> int:
        return len(self.entries)


def scan_local_tree(
        root: Any,
        *,
        strm_only: bool = True,
        read_content: bool = False,
        max_depth: int = 64,
) -> LocalTree:
    """递归扫描本地镜像根，返回相对路径树。

    ``strm_only=True`` 时只收 ``.strm``（用于 diff / remove_unless）；
    ``False`` 时连目录与其它文件一起收（用于残留 STRM 扫描）。
    """
    tree = LocalTree(root)
    base = tree.root
    if not str(base) or not base.is_dir():
        return tree
    limit = max(0, int(max_depth or 0))
    stack: List[tuple[Path, int]] = [(base, 0)]
    while stack:
        directory, depth = stack.pop()
        if limit and depth > limit:
            continue
        try:
            children = list(directory.iterdir())
        except OSError as error:
            logger.debug(f"STRM2 本地目录读取失败：{directory}：{error}", exc_info=True)
            continue
        for child in children:
            try:
                relative = child.relative_to(base).as_posix()
                if child.is_symlink() or excluded_directory(child.name):
                    continue
                st = child.stat()
            except (OSError, ValueError) as error:
                logger.debug(f"STRM2 本地条目读取失败：{child}：{error}", exc_info=True)
                continue
            if child.is_dir():
                if not strm_only:
                    tree.entries[relative] = LocalEntry(
                        relative=relative, path=child, is_dir=True,
                        mtime_ns=st.st_mtime_ns,
                    )
                stack.append((child, depth + 1))
                continue
            if strm_only and child.suffix.lower() != ".strm":
                continue
            tree.entries[relative] = LocalEntry(
                relative=relative,
                path=child,
                is_dir=False,
                size=int(st.st_size),
                mtime_ns=st.st_mtime_ns,
                content=child.read_text(encoding="utf-8", errors="replace") if read_content else "",
            )
    return tree
