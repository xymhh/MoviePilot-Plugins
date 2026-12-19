# scan.py —— STRM 全量遍历 + 断点续扫（复用 utils/strm_scan.py）。
"""STRM 全量遍历：新驱动 dict 接口 → 旧工具对象接口的适配层。

旧 ``utils/strm_scan.py::rebuild_strm_tree`` 要的是：
- ``provider.resolve_directory(path)`` → ``DirectoryLookup(checked, directory_id)``
- ``provider.list_directory(cid)`` → ``DirectoryListing(checked, files)``，
  其中 files 是带 ``.id`` / ``.name`` / ``.is_directory`` 的 ``CloudFile``

新驱动 ``P115Provider`` 给的是 dict：
- ``resolve_directory(path)`` → ``{dir_id, path, created, error}``
- ``list_directory(dir_id)`` → ``List[Dict]``（``id / name / is_dir / pickcode …``）

``DirectoryOpsAdapter`` 做这层翻译（不改 driver/p115，不改旧工具）；
``rebuild_full_tree`` 是 ``StrmService.rebuild_full`` 的实现入口。
断点续扫的状态（``load/save/clear_scan_state``）仍在旧工具里，
``state_store`` 仍用插件私有库（``CloudSubscribeDataStore``）。
全量不清理孤儿 STRM（旧语义：``sweep_orphan_strms`` 只在增量路径调用）。
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from ..utils.strm_scan import rebuild_strm_tree as _rebuild_strm_tree

logger = logging.getLogger(__name__)

__all__ = [
    "DirectoryOpsAdapter",
    "rebuild_full_tree",
]


class _DirEntry:
    """``CloudFile`` 的最小替身：旧工具只读这三个属性 + 模板变量来源。"""

    __slots__ = ("id", "name", "is_directory", "pickcode", "playback_values")

    def __init__(
            self,
            file_id: Any,
            name: str,
            is_directory: bool,
            pickcode: str = "",
            playback_values: Optional[Dict[str, str]] = None,
    ) -> None:
        self.id = str(file_id or "")
        self.name = str(name or "")
        self.is_directory = bool(is_directory)
        self.pickcode = str(pickcode or "")
        self.playback_values = dict(playback_values or {})


class _DirectoryLookup:
    """``DirectoryLookup`` 的最小替身（checked / directory_id）。"""

    __slots__ = ("checked", "directory_id")

    def __init__(self, checked: bool, directory_id: Optional[str] = None) -> None:
        self.checked = bool(checked)
        self.directory_id = directory_id


class _DirectoryListing:
    """``DirectoryListing`` 的最小替身（checked / files）。"""

    __slots__ = ("checked", "files")

    def __init__(self, checked: bool, files: Tuple[_DirEntry, ...] = ()) -> None:
        self.checked = bool(checked)
        self.files = tuple(files)


def _entry_from_dict(raw: Any) -> Optional[_DirEntry]:
    """新驱动的 dict 目录项 → ``_DirEntry``；无名项跳过。"""
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name") or "").strip()
    if not name:
        return None
    playback_values = raw.get("playback_values")
    if not isinstance(playback_values, dict):
        playback_values = {}
    pickcode = str(
        raw.get("pickcode") or raw.get("pc")
        or playback_values.get("pickcode") or ""
    )
    return _DirEntry(
        file_id=raw.get("id") or raw.get("fileid") or raw.get("cid") or raw.get("fid"),
        name=name,
        is_directory=bool(raw.get("is_dir") or raw.get("is_directory")),
        pickcode=pickcode,
        playback_values={
            str(key): str(value)
            for key, value in playback_values.items()
            if value is not None
        },
    )


class DirectoryOpsAdapter:
    """新驱动 → 旧目录读写接口的适配器。

    刻意不提供 ``require`` / ``supports`` 属性：旧工具的 ``_directory_ops``
    见到无这两个属性的对象会原样返回本适配器，不再走能力容器分发。
    dev.23 修复 D(c)：新驱动 ``list_directory`` 失败时抛错（见
    ``driver/p115/provider.list_directory``），这里按失败处理
    （``checked=False``）；只有真正返回空列表时才是空目录
    （``checked=True``）。返回 None 也按失败处理，不是空目录。
    """

    def __init__(self, provider: Any) -> None:
        self._provider = provider

    def resolve_directory(self, path: str, create: bool = False) -> _DirectoryLookup:
        resolved = self._provider.resolve_directory(path, create=create)
        if isinstance(resolved, dict):
            dir_id = resolved.get("dir_id")
            if dir_id is None:
                return _DirectoryLookup(False, None)
            return _DirectoryLookup(True, str(dir_id))
        # 兼容返回对象形态的提供方（checked / directory_id 属性）。
        checked = bool(getattr(resolved, "checked", resolved is not None))
        dir_id = getattr(resolved, "directory_id", None)
        return _DirectoryLookup(checked, None if dir_id is None else str(dir_id))

    def list_directory(self, dir_id: Any) -> _DirectoryListing:
        try:
            raw_items = self._provider.list_directory(dir_id)
        except Exception as error:  # noqa: BLE001 - 列目录失败按失败处理并记日志
            logger.warning(f"STRM 全量校准：列目录失败 cid={dir_id}：{error}")
            return _DirectoryListing(False, ())
        if raw_items is None:
            # dev.23 修复 D(c)：返回 None 不是空目录，是失败。
            logger.warning(f"STRM 全量校准：列目录失败 cid={dir_id}：返回 None")
            return _DirectoryListing(False, ())
        if isinstance(raw_items, _DirectoryListing):
            return raw_items
        entries: List[_DirEntry] = []
        for raw in raw_items or []:
            entry = _entry_from_dict(raw)
            if entry is not None:
                entries.append(entry)
        return _DirectoryListing(True, tuple(entries))


def rebuild_full_tree(
        provider: Any,
        generator: Any,
        local_root: str,
        cloud_root: str,
        video_extensions: Iterable[str],
        reference_values: Callable[[Any], Dict[str, str]],
        overwrite: bool = False,
        overwrite_mode: str = "smart",
        progress: Optional[Callable[[Dict[str, int]], None]] = None,
        interval_seconds: float = 1.0,
        time_budget_seconds: float = 0.0,
        state_store: Any = None,
        generate_blacklist: Iterable[str] = (),
) -> Dict[str, Any]:
    """按目录 CID 全量遍历媒体库并补齐 STRM（旧 ``rebuild_strm_tree`` 的新驱动入口）。

    ``time_budget_seconds > 0`` 时到点即保存断点退出，返回
    ``interrupted=1`` + ``pending_directories``，下次运行从断点续扫；
    ``overwrite=False`` 时只补缺失；不清理孤儿 STRM。
    ``generate_blacklist``（dev.19）：命中黑名单的文件名不生成、仍算期望。
    dev.23：返回的 stats 里多 ``resumed``（本轮是否从断点续扫）与
    ``expected_paths``（本对累计的期望集合：断点旧期望 + 本轮新扫）。
    """
    return _rebuild_strm_tree(
        provider=DirectoryOpsAdapter(provider),
        generator=generator,
        local_root=local_root,
        cloud_root=cloud_root,
        video_extensions=video_extensions,
        reference_values=reference_values,
        overwrite=overwrite,
        overwrite_mode=overwrite_mode,
        progress=progress,
        interval_seconds=interval_seconds,
        time_budget_seconds=time_budget_seconds,
        state_store=state_store,
        generate_blacklist=generate_blacklist,
    )
