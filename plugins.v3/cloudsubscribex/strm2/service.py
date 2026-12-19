"""dev.32 STRM2 门面服务：全量/增量/判重/重复扫描/清理队列。

``Strm2Service`` 是介于插件实例与 strm2 子模块之间的 plain 类，
依赖构造注入；旧 ``strm.StrmService`` 保持为薄壳（旧 API 兼容）。
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional

from .episode_identity import episode_numbers_for_season
from .full import FullSyncService
from .generator import StrmGenerater
from .increment import IncrementSyncService
from .localtree import scan_local_tree
from .mediarefresh import MediaRefreshService
from .pan_tree import iter_media_tree
from .remove_unless import RemoveUnlessService

logger = logging.getLogger(__name__)

__all__ = ["Strm2Service", "has_season_episodes"]

_EPISODE_RE = re.compile(
    r"[SE](\d{1,3})[Ee]?(\d{1,4})", re.IGNORECASE
)


def _episode_number(name: str) -> Optional[int]:
    """从 STRM/文件名里取集号（SxxEyy / 第N集 / - NN / 纯集号兜底）。"""
    text = str(name or "")
    match = re.search(r"[Ss]\d{1,3}[Ee](\d{1,4})", text)
    if match:
        return int(match.group(1))
    match = re.search(r"第\s*(\d{1,4})\s*集", text)
    if match:
        return int(match.group(1))
    #  anime 命名：[Group] Show - 02 [1080p].mkv
    match = re.search(r"[-\s](\d{1,4})\s*(?:\[|\(|v\d|\.)", text)
    if match:
        return int(match.group(1))
    return None


def has_season_episodes(
        pan_show_dir: str,
        season: int,
        episodes: Iterable[int],
        *,
        provider: Any = None,
        generator: Any = None,
) -> Dict[int, bool]:
    """判重接管入口：基于 pan_tree 递归判断剧集目录下已有集。

    文件名显式季号优先，其次使用最近的季目录（含扫描根）；无季身份不猜。
    天然覆盖 ``Season N/`` 任意深度；读取失败向调用方抛出，不能当成缺集。
    """
    wanted = {int(episode) for episode in episodes if int(episode or 0) > 0}
    result = {episode: False for episode in wanted}
    if not wanted:
        return result
    found: set[int] = set()
    try:
        for entry in iter_media_tree(pan_show_dir, provider):
            if getattr(entry, "is_dir", False):
                continue
            found.update(episode_numbers_for_season(
                entry.name, entry.path, pan_show_dir, season,
            ))
    except Exception as error:  # noqa: BLE001 - 不完整扫描不能作为缺集依据
        logger.debug(f"STRM2 判重遍历失败：{pan_show_dir}：{error}", exc_info=True)
        raise
    for episode in wanted:
        result[episode] = episode in found
    return result


class Strm2Service:
    """STRM2 门面：持有 generator / full / increment / cleanup queue。"""

    def __init__(
            self,
            generator: StrmGenerater,
            provider: Any = None,
            *,
            state_store: Any = None,
            cleanup_queue: Any = None,
            notify_fn: Optional[Callable[[str], bool]] = None,
            media_refresh: Any = None,
            config: Optional[Mapping[str, Any]] = None,
    ) -> None:
        self.generator = generator
        self.provider = provider
        self.state_store = state_store
        self.cleanup_queue = cleanup_queue
        self.config = dict(config or {})
        generator.upgrade_mode = self.config.get("upgrade_mode", "coexist")
        self.remove_unless = RemoveUnlessService(
            getattr(generator, "mirror_root", ""),
            history_store=self._runtime_store("strm2_remove_unless"),
            cleanup_queue=cleanup_queue,
            notify_fn=notify_fn,
            max_threshold=int(self.config.get("strm2_remove_unless_max_threshold", 20) or 0),
            stable_threshold=int(self.config.get("strm2_remove_unless_stable_threshold", 3) or 0),
            remove_strm=bool(self.config.get("strm2_remove_unless_strm", False)),
            remove_dir=bool(self.config.get("strm2_remove_unless_dir", False)),
            remove_file=bool(self.config.get("strm2_remove_unless_file", False)),
            confirm_mode=str(self.config.get("strm2_cleanup_confirm_mode", "none") or "none"),
        )
        self.media_refresh_service = MediaRefreshService(
            refresh_fn=getattr(media_refresh, "refresh_media_servers", None),
            mediainfo_scheduler=(
                getattr(media_refresh, "schedule_mediainfo", None)
                if bool(self.config.get("strm2_emby_mediainfo_enabled", True)) else None
            ),
            enabled=bool(self.config.get("strm2_media_server_refresh_enabled", True)),
            mediainfo_enabled=bool(self.config.get("strm2_emby_mediainfo_enabled", True)),
            delay_seconds=int(self.config.get("strm2_media_server_refresh_delay", 0) or 0),
        )
        self.full = FullSyncService(
            generator, provider,
            state_store=self._runtime_store("strm2_full_state"),
            time_budget_seconds=float(self.config.get("strm_full_scan_budget", 0) or 0),
            remove_unless_service=self.remove_unless,
            media_refresh=self.media_refresh_service,
        )
        self.increment = IncrementSyncService(
            generator, provider,
            remove_unless_service=self.remove_unless,
            media_refresh=self.media_refresh_service,
        )
        self.running = False
        self.last_stats: Dict[str, Any] = {}

    def _runtime_store(self, namespace: str) -> Any:
        factory = getattr(self.state_store, "runtime_store", None)
        if not callable(factory):
            return None
        try:
            return factory(namespace)
        except Exception as error:  # noqa: BLE001 - 存储不可用时按无持久化走
            logger.debug(f"STRM2 运行时存储不可用：{namespace}：{error}", exc_info=True)
            return None

    # ---- 全量 / 增量 ----
    def full_scan(self) -> Dict[str, Any]:
        if self.running:
            return {"skipped": "running"}
        self.running = True
        try:
            stats = self.full.run(
                overwrite_mode=str(self.config.get("strm2_overwrite_mode", "smart") or "smart"),
                remove_unless=self.remove_unless.remove_strm or self.remove_unless.remove_dir,
            )
            self.last_stats = {"mode": "full", **stats}
            return self.last_stats
        finally:
            self.running = False

    def increment_scan(self) -> Dict[str, Any]:
        if self.running:
            return {"skipped": "running"}
        self.running = True
        try:
            stats = self.increment.run(
                remove_unless=self.remove_unless.remove_strm and not self.remove_unless.remove_dir,
            )
            self.last_stats = {"mode": "increment", **stats}
            return self.last_stats
        finally:
            self.running = False

    def status(self) -> Dict[str, Any]:
        """``/strm2/status`` 的数据源。"""
        return {
            "running": bool(self.running),
            "last_stats": dict(self.last_stats),
            "checkpoint": (self.full.current_state() if hasattr(self.full, "current_state") else {}),
            "mirror_root": str(getattr(self.generator, "mirror_root", "") or ""),
            "pan_media_root": str(getattr(self.generator, "pan_media_root", "/") or "/"),
        }

    # ---- 判重（供 episode_dedup 调用） ----
    def has_season_episodes(
            self, pan_show_dir: str, season: int, episodes: Iterable[int]
    ) -> Dict[int, bool]:
        return has_season_episodes(
            pan_show_dir, season, episodes, provider=self.provider,
            generator=self.generator,
        )

    def episode_versions(
            self, pan_show_dir: str, season: int
    ) -> Dict[int, List[Dict[str, Any]]]:
        """只归组目标季的现有版本；季身份与 has_season_episodes 共用。"""
        versions: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        try:
            for entry in iter_media_tree(pan_show_dir, self.provider):
                if getattr(entry, "is_dir", False):
                    continue
                for number in sorted(episode_numbers_for_season(
                        entry.name, entry.path, pan_show_dir, season,
                )):
                    versions[number].append({
                        "file_id": entry.id,
                        "file_name": entry.name,
                        "cloud_dir": pan_show_dir,
                        "cloud_path": entry.path,
                        "file_size": int(entry.size or 0),
                        "source": "STRM2 镜像树",
                    })
        except Exception as error:  # noqa: BLE001 - 不完整扫描不能作为洗版基线
            logger.debug(f"STRM2 洗版基线遍历失败：{pan_show_dir}：{error}", exc_info=True)
            raise
        return dict(versions)

    # ---- 重复 STRM 治理 ----
    def dedup_scan(self) -> Dict[str, Any]:
        """扫描镜像根下「同一集号多份 STRM」的历史残留（只登记不删）。"""
        root = str(getattr(self.generator, "mirror_root", "") or "")
        tree = scan_local_tree(root, strm_only=True)
        groups: Dict[str, List[str]] = defaultdict(list)
        for entry in tree.entries.values():
            if entry.is_dir:
                continue
            relative = entry.relative
            number = _episode_number(relative)
            if number is None:
                continue
            parent = relative.rsplit("/", 1)[0] if "/" in relative else ""
            key = f"{parent}|{number}"
            groups[key].append(str(entry.path))
        duplicates = {
            key: sorted(paths) for key, paths in groups.items() if len(paths) > 1
        }
        result: Dict[str, Any] = {
            "duplicate_groups": len(duplicates),
            "duplicate_files": sum(len(paths) for paths in duplicates.values()),
            "groups": duplicates,
            "request_id": "",
        }
        if duplicates and self.cleanup_queue is not None:
            paths = [path for group in duplicates.values() for path in group[1:]]
            append = getattr(self.cleanup_queue, "append_batch", None)
            if callable(append):
                result["request_id"] = append(
                    paths, scope="strm2-dedup",
                    note="dev.32 历史重复 STRM（镜像模式不应再产生）",
                )
        return result

    # ---- 确认队列薄壳 ----
    def cleanup_pending(self, status: str = "pending") -> List[Dict[str, Any]]:
        if self.cleanup_queue is None:
            return []
        return list(self.cleanup_queue.list_batches(status))

    def cleanup_execute(self, request_id: str) -> Dict[str, Any]:
        if self.cleanup_queue is None:
            return {"ok": False, "error": "清理队列未就绪", "deleted": []}
        return dict(self.cleanup_queue.execute_batch(
            request_id,
            on_deleted=getattr(self.generator, "on_strm_deleted", None),
        ) or {})

    def cleanup_cancel(self, request_id: str) -> bool:
        if self.cleanup_queue is None:
            return False
        return bool(self.cleanup_queue.cancel_batch(request_id))
