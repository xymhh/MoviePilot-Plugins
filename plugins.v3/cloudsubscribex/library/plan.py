"""整理扫描与成组（重构阶段 C，整理部分）。

本模块只放扫描/成组的纯逻辑，不碰 MoviePilot 运行时与插件实例：

- 扫描遍历、季集解析、成组、去重、字幕关联全部复用现有的
  ``utils/organize_plan.py``（直接 import，不复制代码）；
- 新驱动（``driver/p115/provider.py`` 的 ``P115Provider``）返回的是
  dict（``resolve_directory`` → ``{dir_id, path, ...}``、
  ``list_directory`` → ``[dict, ...]``），而 ``scan_entries`` 要的是
  带 ``.checked`` / ``.directory_id`` / ``.files`` 的对象形态——
  ``ScanningProvider`` 是这两者之间的适配层；
- 增量扫描（旧实现没有，架构文档 §6.2 新增）：同一个
  ``ScanningProvider`` 在带快照时，用目录 ``modify_time`` 对账跳过
  未变目录，整棵子树直接用快照里的目录清单，不再发列目录请求。

快照格式（JSON 安全，可直接落插件私有库）::

    {
        "version": 1,
        "source": "/Alist/影视/moviepilot/转存",
        "dirs": {
            "/Alist/影视/moviepilot/转存/某剧": {
                "mtime": 1730000000,
                "listing": [ {provider list_directory 的原始 dict}, ... ],
            },
            ...
        },
    }

快照只认“目录 modify_time 没变 ⇒ 子树没变”。115 是否在文件增删时
刷新父目录 modify_time 由服务端决定；若某次增量漏扫，手动跑一次
全量即可恢复（手动触发一律不带快照，见 ``service.py``）。
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from ..utils.organize_plan import (
    VIDEO_EXTENSIONS,
    SUBTITLE_EXTENSIONS,
    OrganizeEntry,
    PackagePlan,
    ScanResult,
    ScanStats,
    VideoCandidate,
    associate_subtitles,
    build_packages,
    clean_title,
    dedupe_episodes,
    is_subtitle,
    is_video,
    package_key,
    package_name,
    parse_episode,
    parse_season,
    safe_join,
    scan_entries,
    suffix_name,
)

logger = logging.getLogger(__name__)

__all__ = [
    "QUARANTINE_DIR",
    "SNAPSHOT_KEY",
    "SNAPSHOT_VERSION",
    "OrganizeEntry",
    "PackagePlan",
    "ScanResult",
    "ScanStats",
    "VideoCandidate",
    "VIDEO_EXTENSIONS",
    "SUBTITLE_EXTENSIONS",
    "ScanningProvider",
    "associate_subtitles",
    "build_packages",
    "clean_title",
    "dedupe_episodes",
    "entry_from_dict",
    "entry_to_dict",
    "filter_quarantined",
    "is_subtitle",
    "is_video",
    "load_snapshot",
    "package_key",
    "package_name",
    "parse_episode",
    "parse_season",
    "safe_join",
    "save_snapshot",
    "scan_entries",
    "scan_source",
    "suffix_name",
]

#: 识别失败的分组挪到源目录下这个子目录（旧 OrganizeService 1.35.6）。
QUARANTINE_DIR = "_未识别"

#: 增量扫描快照在 state_store 里的 key。壳注入的 state_store 应为
#: ``CloudSubscribeDataStore.runtime_store("organize")``（与 STRM 断点
#: 续扫同库不同 namespace/key），或任意支持 ``load(key, default)`` /
#: ``save(key, value)`` 的对象，或普通 dict（测试用）。
SNAPSHOT_KEY = "scan_snapshot"
SNAPSHOT_VERSION = 1

#: 快照里每个目录清单只保留这些键（provider 原始 dict 的子集），保证
#: JSON 可序列化、也避免把缓存里的临时字段带进私有库。
_LISTING_KEYS = (
    "id", "fileid", "name", "path", "parent_path",
    "is_dir", "type", "size", "modify_time", "pickcode",
)


# ----------------------------------------------------------------------
# state_store 读写（dict / load+save 对象 / get+set 对象 三种形态）
# ----------------------------------------------------------------------
def _store_load(store: Any, key: str, default: Any = None) -> Any:
    if store is None:
        return default
    loader = getattr(store, "load", None)
    if callable(loader):
        try:
            return loader(key, default)
        except TypeError:
            return loader(key)
    getter = getattr(store, "get", None)
    if callable(getter):
        return getter(key, default)
    try:
        return store[key]
    except Exception:  # noqa: BLE001 - 非常规 store 一律按缺失处理
        return default


def _store_save(store: Any, key: str, value: Any) -> bool:
    if store is None:
        return False
    saver = getattr(store, "save", None)
    if callable(saver):
        saver(key, value)
        return True
    setter = getattr(store, "set", None)
    if callable(setter):
        setter(key, value)
        return True
    try:
        store[key] = value
    except Exception as error:  # noqa: BLE001
        logger.debug("整理快照保存失败：%s", error)
        return False
    return True


def load_snapshot(state_store: Any, source: str) -> Optional[Dict[str, Any]]:
    """从 state_store 读某源目录的增量扫描快照；版本/源不符返回 None。"""
    payload = _store_load(state_store, SNAPSHOT_KEY, None)
    if not isinstance(payload, dict):
        return None
    if payload.get("version") != SNAPSHOT_VERSION:
        return None
    if str(payload.get("source") or "") != str(source or ""):
        return None
    dirs = payload.get("dirs")
    if not isinstance(dirs, dict):
        return None
    return payload


def save_snapshot(
    state_store: Any, source: str, snapshot: Optional[Dict[str, Any]]
) -> bool:
    """把一次扫描得到的快照写回 state_store；无 store 时返回 False。"""
    if not isinstance(snapshot, dict):
        return False
    payload = {
        "version": SNAPSHOT_VERSION,
        "source": str(source or ""),
        "dirs": snapshot.get("dirs") or {},
    }
    return _store_save(state_store, SNAPSHOT_KEY, payload)


# ----------------------------------------------------------------------
# OrganizeEntry <-> 快照 dict（只存可 JSON 序列化的字段）
# ----------------------------------------------------------------------
def entry_to_dict(entry: OrganizeEntry) -> Dict[str, Any]:
    return {
        "file_id": str(entry.file_id),
        "name": str(entry.name),
        "size": int(entry.size or 0),
        "parent_path": str(entry.parent_path or ""),
        "is_video": bool(entry.is_video),
        "is_subtitle": bool(entry.is_subtitle),
    }


def entry_from_dict(data: Dict[str, Any]) -> OrganizeEntry:
    return OrganizeEntry(
        file_id=str(data.get("file_id") or ""),
        name=str(data.get("name") or ""),
        size=int(data.get("size") or 0),
        parent_path=str(data.get("parent_path") or ""),
        is_video=bool(data.get("is_video")),
        is_subtitle=bool(data.get("is_subtitle")),
        cloud_file=None,
    )


def filter_quarantined(
    entries: Sequence[OrganizeEntry],
    quarantine_dir: str = QUARANTINE_DIR,
) -> List[OrganizeEntry]:
    """跳过已在 ``_未识别`` 隔离目录下的条目（旧 OrganizeService 1.35.6）。"""
    marker = f"/{quarantine_dir}/"
    kept = []
    for entry in entries or ():
        parent = str(getattr(entry, "parent_path", "") or "")
        if marker in f"{parent}/":
            continue
        kept.append(entry)
    return kept


# ----------------------------------------------------------------------
# ScanningProvider：新驱动 dict API → scan_entries 的对象形态 + 快照
# ----------------------------------------------------------------------
def _clean_listing(raw: Any) -> List[Dict[str, Any]]:
    """provider.list_directory 的原始返回 → 快照可存的 dict 列表。"""
    cleaned: List[Dict[str, Any]] = []
    for item in raw or ():
        if not isinstance(item, dict):
            continue
        cleaned.append(
            {key: item.get(key) for key in _LISTING_KEYS if key in item}
        )
    return cleaned


def _to_listing_item(raw: Dict[str, Any]) -> SimpleNamespace:
    """provider 的 dict 条目 → scan_entries 要的对象形态。"""
    return SimpleNamespace(
        id=str(raw.get("id") or raw.get("fileid") or ""),
        fileid=str(raw.get("fileid") or raw.get("id") or ""),
        name=str(raw.get("name") or ""),
        is_directory=bool(raw.get("is_dir")),
        size=int(raw.get("size") or 0),
        modify_time=raw.get("modify_time"),
        pickcode=raw.get("pickcode"),
        path=str(raw.get("path") or ""),
    )


class ScanningProvider:
    """供 ``scan_entries`` 使用的 provider 适配层。

    - ``resolve_directory`` / ``list_directory`` 的出入形态与旧能力对象
      一致（``checked`` / ``directory_id`` / ``files``），内部走新驱动
      的 dict API；
    - 构造时传 ``snapshot``（``load_snapshot`` 的返回值）即开启增量：
      列目录前先对 ``modify_time``——与快照一致且清单已缓存时直接用
      缓存，不调驱动；不一致或无缓存时正常列目录，并把新鲜清单记入
      新快照（``new_snapshot()`` 取回，调用方写回 state_store）；
    - 不传快照时就是纯适配，全量扫描；``scanned_dirs`` /
      ``skipped_dirs`` 记录本次实际列目录 / 快照命中的目录数。
    """

    def __init__(
        self, provider: Any, snapshot: Optional[Dict[str, Any]] = None
    ) -> None:
        self._provider = provider
        self._snapshot_dirs: Dict[str, Dict[str, Any]] = {}
        if isinstance(snapshot, dict):
            raw_dirs = snapshot.get("dirs")
            if isinstance(raw_dirs, dict):
                self._snapshot_dirs = raw_dirs
        self._cid_to_path: Dict[str, str] = {}
        self._known_mtime: Dict[str, Any] = {}
        self._new_dirs: Dict[str, Dict[str, Any]] = {}
        self.scanned_dirs = 0
        self.skipped_dirs = 0

    # -- scan_entries 调用的形态 --
    def resolve_directory(
        self, path: str, create: bool = False
    ) -> SimpleNamespace:
        resolved = self._provider.resolve_directory(path, create=create)
        if isinstance(resolved, dict):
            dir_id = resolved.get("dir_id")
        else:
            dir_id = getattr(resolved, "dir_id", None)
        if dir_id is not None:
            self._cid_to_path[str(dir_id)] = "/" + str(path or "/").strip("/")
        return SimpleNamespace(
            checked=dir_id is not None, directory_id=dir_id
        )

    def list_directory(self, dir_id: Any) -> SimpleNamespace:
        cid = str(dir_id)
        path = self._cid_to_path.get(cid, "")
        cached = self._lookup_cached(cid, path)
        if cached is not None:
            self.skipped_dirs += 1
            self._register_children(path, cached)
            return SimpleNamespace(
                checked=True, files=[_to_listing_item(item) for item in cached]
            )
        # dev.23：底层 list_directory 失败改抛错后这里接住，按未检出
        # 处理（checked=False），不把异常往上捅、也不按空目录算。
        try:
            raw = self._provider.list_directory(dir_id) or []
        except Exception:
            return SimpleNamespace(checked=False, files=[])
        cleaned = _clean_listing(raw)
        self.scanned_dirs += 1
        if path:
            self._new_dirs[path] = {
                "mtime": self._known_mtime.get(cid),
                "listing": cleaned,
            }
        self._register_children(path, cleaned)
        return SimpleNamespace(
            checked=True, files=[_to_listing_item(item) for item in cleaned]
        )

    # -- 快照对账 --
    def _lookup_cached(
        self, cid: str, path: str
    ) -> Optional[List[Dict[str, Any]]]:
        """该目录的快照清单：mtime 对得上才命中，否则返回 None。"""
        if not path or path not in self._snapshot_dirs:
            return None
        known = self._known_mtime.get(cid)
        if known is None:
            return None  # 根目录：不知道 mtime，永不跳过
        record = self._snapshot_dirs.get(path) or {}
        if record.get("mtime") is None or record.get("mtime") != known:
            return None
        listing = record.get("listing")
        if not isinstance(listing, list):
            return None
        self._new_dirs[path] = {
            "mtime": record.get("mtime"),
            "listing": _clean_listing(listing),
        }
        return self._new_dirs[path]["listing"]

    def _register_children(
        self, parent_path: str, listing: List[Dict[str, Any]]
    ) -> None:
        """把清单里的子目录记下来（cid → 路径 / modify_time），供下次
        ``list_directory`` 对账用。"""
        if not parent_path:
            return
        base = parent_path.rstrip("/")
        for item in listing:
            if not item.get("is_dir"):
                continue
            child_id = str(item.get("id") or item.get("fileid") or "")
            if not child_id:
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            child_path = f"{base}/{name}" if base else f"/{name}"
            self._cid_to_path[child_id] = child_path
            self._known_mtime[child_id] = item.get("modify_time")

    def new_snapshot(self, source: str) -> Dict[str, Any]:
        """本次扫描覆盖到的目录快照（调用方经 ``save_snapshot`` 写回）。"""
        return {
            "version": SNAPSHOT_VERSION,
            "source": str(source or ""),
            "dirs": dict(self._new_dirs),
        }


# ----------------------------------------------------------------------
# 扫描入口
# ----------------------------------------------------------------------
def scan_source(
    provider: Any,
    source_root: str,
    *,
    snapshot: Optional[Dict[str, Any]] = None,
    max_files: int = 500,
    max_depth: int = 8,
    max_entries: Optional[int] = None,
    stop_requested: Optional[Callable[[], bool]] = None,
    progress: Optional[Callable[[ScanStats], None]] = None,
) -> Tuple[ScanResult, Dict[str, Any], Dict[str, int]]:
    """扫一个源目录（只读不写），返回 ``(结果, 新快照, 扫描信息)``。

    ``snapshot`` 非空时走增量（跳过 modify_time 未变的目录）；
    为空时全量。两种情况都会产出新快照（全量扫描的新快照可作为下次
    增量的基线），调用方决定是否写回 state_store。``info`` 含
    ``scanned_dirs``（实际列目录数）与 ``skipped_dirs``（快照命中数）。
    """
    root = "/" + str(source_root or "/").strip("/")
    scanning = ScanningProvider(provider, snapshot)
    result = scan_entries(
        scanning,
        root,
        max_files=max_files,
        max_depth=max_depth,
        max_entries=max_entries if max_entries is not None else max(max_files * 5, 2000),
        stop_requested=stop_requested,
        progress=progress,
    )
    info = {
        "scanned_dirs": scanning.scanned_dirs,
        "skipped_dirs": scanning.skipped_dirs,
    }
    return result, scanning.new_snapshot(root), info
