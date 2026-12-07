"""后处理批量会话上下文（跨 mixin 共享）。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from ...utils import MediaFileParser


class DirectoryFileIndex(dict):
    """支持文件名直接访问与动态网盘哈希（如 sha1, md5, sha256）及剧集季集 O(1) 快速反查的目录文件索引对象。"""

    def __init__(
            self,
            files: Optional[List[Any]] = None,
            algorithms: Optional[Set[str]] = None,
    ):
        super().__init__()
        self.by_hash: Dict[str, Any] = {}
        self.by_season_episode: Dict[Tuple[int, int], Any] = {}
        self.algorithms = frozenset(str(a).lower() for a in (algorithms or {"sha1", "md5"}))
        if files:
            for file_obj in files:
                self.add_file(file_obj)

    @property
    def by_sha1(self) -> Dict[str, Any]:
        return self.by_hash

    def add_file(self, file_obj: Any) -> None:
        name = getattr(file_obj, "name", None) or (file_obj.get("name") if isinstance(file_obj, dict) else None)
        if name:
            self[name] = file_obj
            se = MediaFileParser.extract_season_episode(name)
            if se and se not in self.by_season_episode:
                self.by_season_episode[se] = file_obj
        for algo in self.algorithms:
            val = getattr(file_obj, algo, None) or (file_obj.get(algo) if isinstance(file_obj, dict) else None)
            if val:
                self.by_hash[str(val).strip().upper()] = file_obj

    def remove_file(self, file_obj: Any) -> None:
        name = getattr(file_obj, "name", None) or (file_obj.get("name") if isinstance(file_obj, dict) else None)
        if name and name in self:
            del self[name]
            se = MediaFileParser.extract_season_episode(name)
            if se and self.by_season_episode.get(se) == file_obj:
                self.by_season_episode.pop(se, None)
        for algo in self.algorithms:
            val = getattr(file_obj, algo, None) or (file_obj.get(algo) if isinstance(file_obj, dict) else None)
            if val:
                self.by_hash.pop(str(val).strip().upper(), None)

    def get_by_hash(self, file_hash: str) -> Optional[Any]:
        if not file_hash:
            return None
        return self.by_hash.get(str(file_hash).strip().upper())

    def get_by_sha1(self, sha1: str) -> Optional[Any]:
        return self.get_by_hash(sha1)

    def get_by_season_episode(self, season: int, episode: int) -> Optional[Any]:
        return self.by_season_episode.get((season, episode))


class PostprocessBatchContext:
    """后处理单次批量执行会话上下文。"""

    def __init__(
            self,
            pending: Dict[str, Dict[str, Any]],
            pending_snapshot: Dict[str, Dict[str, Any]],
            due_keys: List[str],
            now: float,
            monitor_token: str,
            task_map: Dict[str, Any],
            tasks_valid: bool,
            subscribe_cache: Dict[int, Any],
    ):
        self.pending = pending
        self.pending_snapshot = pending_snapshot
        self.due_keys = due_keys
        self.now = now
        self.monitor_token = monitor_token
        self.task_map = task_map
        self.tasks_valid = tasks_valid
        self.subscribe_cache = subscribe_cache

        self.completed: int = 0
        self.failed: int = 0
        self.committed_keys: Set[str] = set()

        self.directory_snapshots: Dict[str, Tuple[bool, DirectoryFileIndex]] = {}
        self.media_context_cache: Dict[Tuple[Any, ...], Tuple[Any, Dict[str, Any]]] = {}
        self.prepared_files: Dict[str, Any] = {}
        self.moved_files: Dict[str, Any] = {}
        self.upgrade_delete_batch: Dict[str, Dict[str, Any]] = {}
        self.subscription_batches: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
        self.finalized_details: List[Dict[str, Any]] = []
        self.notification_contexts: List[Tuple[Dict[str, Any], str]] = []

    def sync_rename(self, dir_path: str, old_file: Any, new_file: Any) -> None:
        """重命名成功后直接在内存索引中同步更新，避免向网盘重新发请求。"""
        normalized_dir = str(dir_path or "").rstrip("/")
        if normalized_dir in self.directory_snapshots:
            valid, index = self.directory_snapshots[normalized_dir]
            if valid and isinstance(index, DirectoryFileIndex):
                index.remove_file(old_file)
                index.add_file(new_file)

    def sync_move(self, src_dir: str, dst_dir: str, file_obj: Any) -> None:
        """移动成功后跨目录同步内存索引，免除双方目录的网络二次扫描。"""
        src_norm = str(src_dir or "").rstrip("/")
        dst_norm = str(dst_dir or "").rstrip("/")
        if src_norm in self.directory_snapshots:
            valid, index = self.directory_snapshots[src_norm]
            if valid and isinstance(index, DirectoryFileIndex):
                index.remove_file(file_obj)
        if dst_norm in self.directory_snapshots:
            valid, index = self.directory_snapshots[dst_norm]
            if valid and isinstance(index, DirectoryFileIndex):
                index.add_file(file_obj)
