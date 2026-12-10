"""dev.32 增量同步：115 树 vs 本地镜像树 diff（addition-only）。

照搬 PSH ``increment.py`` 的 ``__generate_pan_tree`` /
``__generate_local_tree`` / ``compare_trees`` 语义：
只取「网盘有、本地无」的 addition；存量文件绝不改写（mtime 不变）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set

from .generator import StrmGenerater
from .localtree import LocalTree, scan_local_tree
from .pan_tree import iter_media_tree

logger = logging.getLogger(__name__)

__all__ = ["IncrementSyncService", "TreeDiff", "diff_trees"]


@dataclass
class TreeDiff:
    """115 树与本地镜像树的差异。"""
    additions: Dict[str, Any] = field(default_factory=dict)
    removals: Set[str] = field(default_factory=set)
    pan_paths: Set[str] = field(default_factory=set)
    local_paths: Set[str] = field(default_factory=set)

    @property
    def addition_count(self) -> int:
        return len(self.additions)

    @property
    def removal_count(self) -> int:
        return len(self.removals)


def diff_trees(
        pan_entries: Iterable[Any],
        local_tree: LocalTree | Mapping[str, Any],
        generator: StrmGenerater,
) -> TreeDiff:
    """构建 diff，只保留 addition（网盘有、本地无的 STRM 相对路径）。

    ``pan_entries`` 为 ``iter_media_tree`` 的产出（含目录节点）；
    ``generator.relative_path`` 负责「115 文件名 → 镜像相对路径」换算，
    镜像路径逐级对应，目录新增天然随文件创建。
    """
    if isinstance(local_tree, LocalTree):
        local_paths = local_tree.paths()
    elif isinstance(local_tree, Mapping):
        local_paths = {str(path).strip("/") for path in local_tree}
    else:
        local_paths = set()
    result = TreeDiff(local_paths=set(local_paths))
    for entry in pan_entries:
        if getattr(entry, "is_dir", False):
            continue
        relative = generator.relative_path(entry)
        if not relative:
            continue
        result.pan_paths.add(relative)
        if relative not in local_paths:
            result.additions[relative] = entry
    result.removals = {
        path for path in local_paths if path not in result.pan_paths
    }
    return result


class IncrementSyncService:
    """增量同步门面：build pan tree → build local tree → diff → 只补缺。"""

    def __init__(
            self,
            generator: StrmGenerater,
            provider: Any = None,
            *,
            remove_unless_service: Any = None,
            media_refresh: Any = None,
    ) -> None:
        self.generator = generator
        self.provider = provider
        self.remove_unless_service = remove_unless_service
        self.media_refresh = media_refresh
        self.last_stats: Dict[str, Any] = {}

    def pan_tree(self) -> List[Any]:
        """115 树（经驱动 DIRECTORY_READ，递归任意深度）。"""
        return list(iter_media_tree(
            str(getattr(self.generator, "pan_media_root", "/") or "/"),
            self.provider,
        ))

    def local_tree(self) -> LocalTree:
        return scan_local_tree(
            self.generator.mirror_root, strm_only=True, read_content=False
        )

    def run(
            self,
            *,
            entries: Optional[Iterable[Any]] = None,
            writer: Any = None,
            remove_unless: bool = False,
            do_media_refresh: bool = True,
    ) -> Dict[str, Any]:
        pan_entries = list(entries) if entries is not None else self.pan_tree()
        local = self.local_tree()
        diff = diff_trees(pan_entries, local, self.generator)
        stats: Dict[str, Any] = {
            "pan_files": len(diff.pan_paths),
            "local_files": len(diff.local_paths),
            "created": 0,
            "updated": 0,
            "skipped": len(diff.pan_paths) - diff.addition_count,
            "errors": 0,
            "additions": diff.addition_count,
            "dirs_created": 0,
        }
        if writer is None:
            from .full import WriteQueue
            writer = WriteQueue(
                buffer=int(getattr(self.generator, "writer_buffer", 0) or 64),
                overwrite_mode="skip",
            )
        for relative, entry in diff.additions.items():
            plan = self.generator.plan(entry)
            if plan is None:
                continue
            writer.add(plan["path"], plan["content"])
        if hasattr(writer, "flush"):
            writer.flush()
        if hasattr(writer, "stats"):
            stats["created"] = int(writer.stats.get("created", 0))
            stats["updated"] = int(writer.stats.get("updated", 0))
            stats["errors"] = int(writer.stats.get("errors", 0))
        written = getattr(writer, "written_paths", [])
        if remove_unless and self.remove_unless_service is not None:
            stats["remove_unless"] = self.remove_unless_service.run(
                expected_paths=sorted(diff.pan_paths), scope="increment",
            )
        if do_media_refresh and written and self.media_refresh is not None:
            stats["media_refresh"] = self.media_refresh.refresh(written)
        stats["written_paths"] = [str(path) for path in written]
        self.last_stats = stats
        return stats
