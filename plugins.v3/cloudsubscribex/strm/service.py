# service.py —— StrmService：STRM 生成 / 全量 / 增量 / 校验 / 分享 / 迁移。
"""新 STRM 服务：plain 类，依赖构造注入，不挂插件实例、不用 OwnerDelegator。

全部方法是实例方法，绝不用类方法装饰器。

旧语义来源（旧 ``StrmOpsMixin``，只搬语义不搬类）：
- ``generate_strm``：旧 ``_generate_strm``——门禁（总开关 / 生成器 /
  本地根）→ 无 ``target_file`` 时 ``find_file`` 定位 → 模板变量不全时
  按最终文件名重查一次 → ``generator.write`` → 兄弟清理 + 删除屏蔽登记。
- ``rebuild_full``：旧 ``rebuild_strm_files``（去掉 ``bypass_guard`` 包装：
  旁路守卫是 SyncHandler 侧的调用策略，壳在调用处保留即可，见接线契约）。
- ``rebuild_incremental``：旧 ``rebuild_strm_increment_by_tree``，含
  ``sweep_orphan_strms``；导出失败时降级逐目录遍历（旧壳语义）。
- ``verify``：旧实现无独立入口；由增量比对逻辑派生——导出树（或递归
  列目录）vs 本地 ``.strm`` 集合，缺失/孤儿/无效只报数不写盘。
- ``generate_share_strm`` / ``clean_share_strm`` / ``migrate_legacy_strm``：
  旧 ``StrmOpsMixin`` 其余方法，语义不变。
- 不提供 ``generate_or_queue_strm(_batch)``：待终态队列
  （``_queue_file_finalize``）留在 SyncHandler（阶段 D 范围）；调用方
  （transfer_ops / movie / postprocess / retry / pt_upgrade）生成失败时
  自行入队，strm 只提供纯生成 ``generate_strm``。
"""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional

from ..utils.legacy_strm import iter_strm_files, migrate_strm_content
from ..utils.strm_export import (
    remove_unless_strms,
    sweep_orphan_strms,
)
from .cleanup_queue import StrmCleanupQueue
from .duplicates import cleanup_sibling_strms, note_strm_deleted
from .export_tree import rebuild_incremental_tree, unwrap_p115_client, verify_strm_tree
from .sync_paths import (
    format_sync_pair,
    is_blacklisted_filename,
    match_sync_pair,
    parse_blacklist,
    parse_sync_paths,
)
from .generator import (
    StrmGenerator as StrmGenerator,
    StrmTemplateError,
    plan_share_strm_files,
    reference_values_from_dict,
    template_values_complete,
)
from .scan import rebuild_full_tree
from .share_cleaner import ShareStrmCache, parse_share_strm_content

logger = logging.getLogger(__name__)

__all__ = ["StrmService"]

#: #46 strm：单次按路径通知 + 媒体信息触发的文件数上限；与
#: ``subscribe/engine/media_refresh.py`` 的 ``_PATH_UPDATE_LIMIT``
#: 同口径——超了改全库刷新，不再逐路径触发（防打满 256 触发队列）。
MEDIAINFO_PATH_LIMIT = 500

#: 全量预算默认值（产品文档 §4.6：全量默认关、手动触发；预算做成配置键
#: ``strm_full_scan_budget``，默认 900 秒——配置键本身由集成步骤新增，
#: 壳把读到的值传给 ``rebuild_full(time_budget_seconds=…)``）。
DEFAULT_FULL_SCAN_BUDGET_SECONDS = 900
#: 增量默认超时（旧 ``rebuild_strm_increment_by_tree`` 默认值）。
DEFAULT_INCREMENT_TIMEOUT_SECONDS = 600.0

_EMPTY_STATS: Dict[str, int] = {
    "directories": 0, "files": 0, "created": 0,
    "updated": 0, "skipped": 0, "errors": 0,
}
_EMPTY_INCREMENT_STATS: Dict[str, int] = dict(
    _EMPTY_STATS, **{"exported": 0, "orphans": 0},
)


class _RecordingGenerator:
    """记录型生成器包装：透传一切调用，只记下全量/增量走过的路径。

    #46 strm：全量与增量只返回统计不回传路径；媒体服务器通知 +
    媒体信息触发需要“新增/变化路径”，全量孤儿清扫需要“期望路径集合”
    （每段云视频对应的本地 .strm）。包装 ``local_path``（期望集合）
    与 ``write``（新增/变化集合），其余属性与方法原样透传。
    """

    def __init__(self, generator: Any) -> None:
        object.__setattr__(self, "_generator", generator)
        object.__setattr__(self, "expected_paths", [])
        object.__setattr__(self, "written_paths", [])

    def local_path(self, *args: Any, **kwargs: Any) -> Path:
        path = self._generator.local_path(*args, **kwargs)
        self.expected_paths.append(Path(path))
        return path

    def write(self, *args: Any, **kwargs: Any) -> Any:
        result = self._generator.write(*args, **kwargs)
        path = result[0] if isinstance(result, tuple) else result
        if path is not None:
            self.written_paths.append(Path(path))
        return result

    def __getattr__(self, name: str) -> Any:
        return getattr(self._generator, name)


class StrmService:
    """新 STRM 服务：plain 类，依赖构造注入。"""

    def __init__(
            self,
            driver: Any = None,
            *,
            driver_getter: Optional[Callable[[], Any]] = None,
            generator: Any = None,
            local_root: str = "",
            cloud_root: str = "/",
            video_extensions: Iterable[str] = (".mkv", ".mp4", ".avi", ".iso"),
            reference_values: Optional[Callable[[Any], Dict[str, str]]] = None,
            state_store: Any = None,
            media_refresh: Any = None,
            on_strm_deleted: Optional[Callable[[Path], None]] = None,
            share_service: Any = None,
            client_getter: Optional[Callable[[], Any]] = None,
            enabled: bool = True,
            required_template_variables: Iterable[str] = ("pickcode",),
            exporter: Any = None,
            cleanup_fn: Optional[Callable[..., List[Path]]] = None,
            full_scan_interval_seconds: float = 1.0,
            # #46 strm：媒体信息触发调度（paths, refreshed）-> 调度数；
            # 未给时从 media_refresh 的属主（SyncHandler 的
            # _media_server_notifier.schedule_mediainfo）防御式解析。
            mediainfo_scheduler: Optional[Callable[..., int]] = None,
            # #46 strm：分享 STRM 生成后入 MP 整理队列的钩子
            # （paths, share_code) -> dict；默认关（见 generate_share_strm）。
            organize_hook: Optional[Callable[..., Dict[str, Any]]] = None,
            # #46 strm：分享 STRM 最小文件大小门槛（字节），0=不限。
            min_file_size: int = 0,
            # #46 strm：分享缓存（{share_code:receive_code:id}→{size,sha1}）；
            # 未给时按需从 state_store.runtime_store("share_strm_cache") 建。
            share_cache: Optional[ShareStrmCache] = None,
            # #46 strm：全量完成后是否清理孤儿（默认关，见 rebuild_full）。
            cleanup_orphans_on_full_scan: bool = False,
            sweep_nfo: bool = False,
            sweep_empty_dirs: bool = False,
            # dev.19：115STRM 式目录对（全量/增量各一组，``本地目录#网盘目录``，
            # None=未配置走旧单根）与生成黑名单、remove_unless 清理开关。
            # 各键默认值见 core/config.py；阈值抄 115STRM（10 / 5）。
            full_sync_paths: Any = None,
            increment_sync_paths: Any = None,
            generate_blacklist: Any = None,
            full_remove_unless: bool = False,
            full_remove_unless_dir: bool = False,
            full_remove_unless_file: bool = False,
            full_remove_unless_max_threshold: int = 10,
            full_remove_unless_stable_threshold: int = 5,
            increment_remove_unless: bool = False,
            increment_remove_unless_dir: bool = False,
            increment_remove_unless_file: bool = False,
            increment_remove_unless_max_threshold: int = 10,
            increment_remove_unless_stable_threshold: int = 5,
            # dev.19：remove_unless 历史计数存储（测试注入用；未给时按需从
            # state_store.runtime_store("strm_remove_unless") 取）。
            remove_unless_history_store: Any = None,
            cleanup_confirm_mode: str = "none",
    ) -> None:
        self._driver = driver
        self._driver_getter = driver_getter
        self._generator = generator
        self._local_root = str(local_root or "")
        self._cloud_root = str(cloud_root or "/")
        # dev.19：目录对配了才生效（空列表/None 都走旧单根）；黑名单全局生效。
        self._full_sync_pairs = (
            parse_sync_paths(full_sync_paths) if full_sync_paths is not None else None
        )
        self._increment_sync_pairs = (
            parse_sync_paths(increment_sync_paths)
            if increment_sync_paths is not None else None
        )
        self._generate_blacklist = tuple(
            parse_blacklist(generate_blacklist)
            if generate_blacklist is not None else ()
        )
        self._full_remove_unless = bool(full_remove_unless)
        self._full_remove_unless_dir = bool(full_remove_unless_dir)
        self._full_remove_unless_file = bool(full_remove_unless_file)
        self._increment_remove_unless = bool(increment_remove_unless)
        self._increment_remove_unless_dir = bool(increment_remove_unless_dir)
        self._increment_remove_unless_file = bool(increment_remove_unless_file)
        try:
            self._full_remove_unless_max_threshold = max(
                0, int(full_remove_unless_max_threshold or 0)
            )
        except (TypeError, ValueError):
            self._full_remove_unless_max_threshold = 10
        try:
            self._full_remove_unless_stable_threshold = max(
                0, int(full_remove_unless_stable_threshold or 0)
            )
        except (TypeError, ValueError):
            self._full_remove_unless_stable_threshold = 5
        try:
            self._increment_remove_unless_max_threshold = max(
                0, int(increment_remove_unless_max_threshold or 0)
            )
        except (TypeError, ValueError):
            self._increment_remove_unless_max_threshold = 10
        try:
            self._increment_remove_unless_stable_threshold = max(
                0, int(increment_remove_unless_stable_threshold or 0)
            )
        except (TypeError, ValueError):
            self._increment_remove_unless_stable_threshold = 5
        self._remove_unless_history_store = remove_unless_history_store
        self._cleanup_confirm_mode = str(cleanup_confirm_mode or "none").strip().lower()
        self._cleanup_queue = self._build_cleanup_queue()
        self._video_extensions = tuple(
            str(ext or "").strip().lower()
            for ext in video_extensions
            if str(ext or "").strip()
        )
        # 模板变量来源：默认 dict → {pickcode, …} 适配（已定决策 2）；
        # 壳也可注入旧 _playback_reference.reference_values 同款可调用对象。
        self._reference_values = reference_values or reference_values_from_dict
        self._state_store = state_store
        self._media_refresh = media_refresh
        self._on_strm_deleted = on_strm_deleted
        self._share_service = share_service
        self._client_getter = client_getter
        self._enabled = bool(enabled)
        self._required_template_variables = tuple(required_template_variables)
        self._exporter = exporter
        self._cleanup_fn = cleanup_fn
        #: 全量遍历的目录间 pacing（秒）：旧 ``_rebuild_strm_files_impl`` 传 1.0；
        #: 小目录单页返回时不经过账号级限流器，全量扫描必须自己减速。
        self._full_scan_interval_seconds = float(full_scan_interval_seconds or 0)
        # #46 strm（见构造器参数注释）。
        self._mediainfo_scheduler = mediainfo_scheduler
        self._organize_hook = organize_hook
        try:
            self._min_file_size = max(0, int(min_file_size or 0))
        except (TypeError, ValueError):
            self._min_file_size = 0
        self._share_cache = share_cache
        self._cleanup_orphans_on_full_scan = bool(cleanup_orphans_on_full_scan)
        self._sweep_nfo = bool(sweep_nfo)
        self._sweep_empty_dirs = bool(sweep_empty_dirs)

    # -- 内部解析 --

    def _build_cleanup_queue(self) -> StrmCleanupQueue:
        store = None
        state_store = getattr(self, "_state_store", None)
        if state_store is not None:
            runtime_store = getattr(state_store, "runtime_store", None)
            if callable(runtime_store):
                try:
                    store = runtime_store("strm_cleanup")
                except Exception as error:  # noqa: BLE001 - 队列不可用时退化为内存空存储
                    logger.debug(f"STRM 清理队列存储初始化失败：{error}", exc_info=True)
        return StrmCleanupQueue(store=store, logger_obj=logger)

    def _apply_cleanup_results(self, deleted: List[Any], *, scope: str) -> None:
        paths = [Path(path) for path in (deleted or [])]
        if not paths:
            return
        if self._cleanup_confirm_mode == "none":
            # 立即删除模式：remove_unless_strms 已删除；这里只登记屏蔽。
            for path in paths:
                note_strm_deleted(path, self._on_strm_deleted)
            return
        # 二次确认模式：remove_unless_strms 用 dry_run 只返回待删集合；
        # 入队后由 UI/TG 确认再执行真正删除。
        self._cleanup_queue.append_batch(
            [str(path) for path in paths], scope=scope,
            remove_file=self._full_remove_unless_file,
            remove_dir=self._full_remove_unless_dir,
            note="already-deleted-by-remove_unless",
        )

    def cleanup_pending(self, status: str = "pending") -> List[Dict[str, Any]]:
        return self._cleanup_queue.list_batches(status)

    def cleanup_execute(self, request_id: str) -> Dict[str, Any]:
        return self._cleanup_queue.execute_batch(
            request_id,
            on_deleted=lambda path: note_strm_deleted(path, self._on_strm_deleted),
        )

    def cleanup_cancel(self, request_id: str) -> bool:
        return self._cleanup_queue.cancel_batch(request_id)

    def _resolve_driver(self) -> Any:
        """取驱动（构造注入优先，``driver_getter`` 懒取次之）。"""
        if self._driver_getter is not None:
            try:
                driver = self._driver_getter()
            except Exception as error:  # noqa: BLE001 - 取驱动失败按未就绪走
                logger.debug(f"STRM：取驱动失败：{error}")
                return None
            if driver is not None:
                return driver
        return self._driver

    def _provider(self) -> Any:
        """驱动 → 业务接口：``P115Driver.provider``，或本身已是 provider。"""
        driver = self._resolve_driver()
        if driver is None:
            return None
        provider = getattr(driver, "provider", None)
        if provider is not None:
            return provider
        return driver

    def _client(self) -> Any:
        """取 115 客户端（供导出目录树用；壳注入的 ``client_getter`` 优先）。

        dev.22 修复 A：``client_getter`` 给的可能是旧驱动的
        ``P115ClientManager``（``.client`` 才是原始 client），先解包；
        解包后为 None（manager 建时无 Cookie，原始 client 不存在）时
        继续走驱动 / provider 回落，不直接返回 None。
        """
        if self._client_getter is not None:
            try:
                client = self._client_getter()
            except Exception as error:  # noqa: BLE001
                logger.debug(f"STRM：取 115 客户端失败：{error}")
                client = None
            client = unwrap_p115_client(client)
            if client is not None:
                return client
        driver = self._resolve_driver()
        if driver is not None:
            client = unwrap_p115_client(getattr(driver, "client", None))
            if client is not None:
                return client
        provider = self._provider()
        if provider is not None:
            return unwrap_p115_client(getattr(provider, "client", None))
        return None

    def _rate_limiter(self) -> Any:
        driver = self._resolve_driver()
        if driver is not None:
            limiter = getattr(driver, "rate_limiter", None)
            if limiter is not None:
                return limiter
        provider = self._provider()
        if provider is not None:
            return getattr(provider, "rate_limiter", None)
        return None

    def _is_enabled(self) -> bool:
        return bool(self._enabled) and self._generator is not None and bool(self._local_root)

    def _active_full_pairs(self) -> Optional[List[tuple]]:
        """生效中的全量目录对；未配/配空时返回 None（走旧单根行为）。"""
        pairs = self._full_sync_pairs
        if not pairs:
            return None
        return list(pairs)

    def _active_increment_pairs(self) -> Optional[List[tuple]]:
        """生效中的增量目录对；未配/配空时返回 None（走旧单根行为）。"""
        pairs = self._increment_sync_pairs
        if not pairs:
            return None
        return list(pairs)

    def _active_union_pairs(self) -> Optional[List[tuple]]:
        """全量+增量目录对的并集（保序去重）；两组都未配时返回 None。"""
        merged: List[tuple] = []
        seen = set()
        for pairs in (self._full_sync_pairs, self._increment_sync_pairs):
            for pair in pairs or ():
                if pair not in seen:
                    seen.add(pair)
                    merged.append(pair)
        return merged or None

    def _remove_unless_store(self) -> Any:
        """remove_unless 历史计数存储（无 state_store 时返回 None）。"""
        if self._remove_unless_history_store is not None:
            return self._remove_unless_history_store
        store = self._state_store
        if store is None:
            return None
        runtime_store = getattr(store, "runtime_store", None)
        if not callable(runtime_store):
            return None
        try:
            resolved = runtime_store("strm_remove_unless")
        except Exception as error:  # noqa: BLE001 - 取不到存储按无历史走
            logger.debug(f"STRM remove_unless 历史存储不可用：{error}")
            return None
        self._remove_unless_history_store = resolved
        return resolved

    @staticmethod
    def _remove_unless_history_key(scope: str, lines: Iterable[str]) -> str:
        """remove_unless 历史分键（115STRM 按目录对行 base64 分键，这里
        全量按整组目录对拼一行分键，增量按单对分键——对一改历史即重置）。"""
        raw = scope + "|" + "\n".join(sorted(str(line) for line in lines))
        return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")

    def _find_file(self, provider: Any, cloud_dir: str, file_name: str) -> Any:
        """按路径 + 文件名定位目标文件（新驱动 dict 形态）。"""
        find_file = getattr(provider, "find_file", None)
        if callable(find_file):
            try:
                found = find_file(cloud_dir, file_name)
            except Exception as error:  # noqa: BLE001 - 查找失败按未就绪走
                logger.debug(f"STRM 目标文件查找失败：{cloud_dir}/{file_name}：{error}")
                return None
            if found is not None:
                return found
            return None
        # 提供方无 find_file 时退回列父目录按名匹配。
        try:
            resolved = provider.resolve_directory(cloud_dir)
        except Exception as error:  # noqa: BLE001
            logger.debug(f"STRM 目标目录解析失败：{cloud_dir}：{error}")
            return None
        dir_id = resolved.get("dir_id") if isinstance(resolved, dict) else getattr(
            resolved, "directory_id", None
        )
        if dir_id is None:
            return None
        try:
            items = provider.list_directory(dir_id) or []
        except Exception as error:  # noqa: BLE001
            logger.debug(f"STRM 目标目录列举失败：{cloud_dir}：{error}")
            return None
        for item in items:
            name = item.get("name") if isinstance(item, dict) else getattr(item, "name", "")
            if str(name or "").strip() == file_name:
                return item
        return None

    def _refresh_strm_target_file(
            self, provider: Any, cloud_dir: str, file_name: str,
    ) -> Any:
        """按最终文件名重新定位目标文件（取目录清单里的完整模板变量）。"""
        if provider is None:
            return None
        try:
            return self._find_file(provider, cloud_dir, file_name)
        except Exception as error:  # noqa: BLE001 - 刷新失败不阻塞 STRM 生成
            logger.debug(f"STRM 目标文件刷新失败：{error}", exc_info=True)
            return None

    def _refresh_media_servers(
            self, paths: Optional[List[Path]], update_type: str,
    ) -> Dict[str, Any]:
        """按路径通知媒体服务器（分享 STRM / 迁移路径用）；未注入时跳过。

        ``paths=None`` 表示全库刷新（``media_refresh`` 侧 ``_PATH_UPDATE_LIMIT``
        超限时也走这条）；空列表表示无事可做，直接返回。
        """
        if self._media_refresh is None:
            return {}
        if paths is not None and not paths:
            return {}
        refresh = getattr(self._media_refresh, "refresh_media_servers", None)
        if not callable(refresh):
            return {}
        try:
            return dict(refresh(paths=paths, update_type=update_type) or {})
        except Exception as error:  # noqa: BLE001 - 刷新失败不影响主流程
            logger.warning(f"媒体服务器刷新失败（{update_type}）：{error}")
            return {}

    def _schedule_mediainfo(
            self, paths: List[Path], refreshed: Dict[str, Any],
    ) -> int:
        """媒体服务器刷新成功后，按路径调度 Emby 媒体信息提取（#46 strm，C）。

        调度器优先用构造注入的 ``mediainfo_scheduler``；未注入时从
        ``media_refresh`` 的属主（SyncHandler）上防御式取
        ``_media_server_notifier.schedule_mediainfo``。只对刷新返回
        ``ok`` 的服务调度；刷新失败的服务不同时触发。
        """
        if not paths or not refreshed:
            return 0
        ok_names = {
            str(name) for name, outcome in refreshed.items()
            if outcome != "failed"
        }
        if not ok_names:
            return 0
        if self._mediainfo_scheduler is not None:
            try:
                return int(
                    self._mediainfo_scheduler(list(paths), dict(refreshed)) or 0
                )
            except Exception as error:  # noqa: BLE001 - 触发失败不影响主流程
                logger.debug(f"Emby 媒体信息提取调度失败：{error}")
                return 0
        owner = getattr(self._media_refresh, "__self__", None)
        notifier = getattr(owner, "_media_server_notifier", None)
        method = getattr(notifier, "schedule_mediainfo", None)
        if not callable(method):
            return 0
        try:
            return int(method(list(paths), service_names=ok_names) or 0)
        except Exception as error:  # noqa: BLE001 - 触发失败不影响主流程
            logger.debug(f"Emby 媒体信息提取调度失败：{error}")
            return 0

    def _refresh_and_schedule_mediainfo(
            self, paths: List[Path], update_type: str,
    ) -> Dict[str, Any]:
        """全量/增量收尾：按新增/变化路径通知媒体服务器并触发媒体信息提取。

        只对新增/变化路径触发；超过 ``MEDIAINFO_PATH_LIMIT``（500）时改全库
        刷新、不再逐路径触发（与 ``media_refresh._PATH_UPDATE_LIMIT`` 同口径，
        防打满 256 触发队列）。返回刷新结果 dict。
        """
        if not paths:
            return {}
        unique = list(dict.fromkeys(Path(path) for path in paths))
        if len(unique) > MEDIAINFO_PATH_LIMIT:
            logger.info(
                f"STRM 变动 {len(unique)} 个文件超过按路径通知上限 "
                f"{MEDIAINFO_PATH_LIMIT}，改全库刷新，不逐路径触发媒体信息提取"
            )
            return self._refresh_media_servers(None, update_type)
        refreshed = self._refresh_media_servers(unique, update_type)
        if refreshed:
            scheduled = self._schedule_mediainfo(unique, refreshed)
            if scheduled:
                logger.debug(f"STRM 变动已调度 Emby 媒体信息提取：{scheduled} 次")
        return refreshed

    def _get_share_cache(self) -> ShareStrmCache:
        """分享缓存（懒建；优先走插件私有库 runtime_store）。"""
        if self._share_cache is not None:
            return self._share_cache
        store = None
        runtime_store = getattr(self._state_store, "runtime_store", None)
        if callable(runtime_store):
            try:
                store = runtime_store("share_strm_cache")
            except Exception as error:  # noqa: BLE001 - 建库失败按内存走
                logger.debug(f"分享缓存库初始化失败，用内存缓存：{error}")
        cache = ShareStrmCache(store)
        self._share_cache = cache
        return cache

    # -- 单文件生成 --

    def is_video_name(self, file_name: str) -> bool:
        """文件名后缀是否在视频扩展名表里（整理完成事件的视频判定用）。

        扩展名表与全量/增量扫描共用 ``video_extensions``（默认
        ``.mkv/.mp4/.avi/.iso``，见构造器），不另起一份。
        """
        delegate = self._strm2_delegate()
        extensions = (
            delegate.generator.video_extensions if delegate is not None
            else self._video_extensions
        )
        suffix = Path(str(file_name or "")).suffix.lower()
        return bool(suffix) and suffix in {str(ext).lower() for ext in extensions}

    def generate_strm(
            self,
            cloud_dir: str,
            file_name: str,
            target_file: Any = None,
            lookup_target: bool = True,
            log_success: bool = True,
    ) -> Optional[Path]:
        """使用网盘提供方的播放引用值生成 STRM（旧 ``_generate_strm`` 语义）。

        ``target_file`` 为新驱动的 dict 形态；未给且 ``lookup_target`` 时
        经驱动 ``find_file`` 定位。生成后做兄弟清理（``cleanup_sibling_strms``），
        被清掉的旧兄弟经 ``on_strm_deleted`` 登记屏蔽。
        STRM2 启用且服务存在时使用镜像生成（含真实 MP 目标路径），不做
        同集兄弟清理；禁用时保留以上旧语义。生成失败返回 None，不抛错。
        """
        if not self._enabled:
            return None
        delegate = self._strm2_delegate()
        if delegate is not None:
            from ..strm2.single_file import generate_single_file

            return generate_single_file(
                delegate, cloud_dir, file_name, target_file=target_file,
                lookup_target=lookup_target, log_success=log_success,
                provider=self._provider(),
            )
        if self._generator is None:
            return None
        if not self._local_root:
            logger.warning("已启用 STRM 直接生成，但未配置本地/挂载媒体根路径")
            return None
        # dev.19：115STRM 式范围——目录对配了时，只生成目录对里的内容，
        # 目录对之外的绝不生成；文件名命中黑名单也不生成。目录对未配时
        # 走旧单根行为（黑名单仍全局生效）。
        pairs = self._active_union_pairs()
        eff_local_root = self._local_root
        eff_cloud_root = self._cloud_root
        if pairs is not None:
            matched = match_sync_pair(cloud_dir, pairs)
            if matched is None:
                logger.info(
                    f"STRM 单文件生成跳过：{cloud_dir} 不在同步目录对里"
                )
                return None
            eff_local_root, eff_cloud_root = matched
        hit = is_blacklisted_filename(file_name, self._generate_blacklist)
        if hit is not None:
            logger.info(
                f"STRM 单文件生成跳过：{file_name} 命中黑名单关键词 {hit}"
            )
            return None
        provider = self._provider()
        if target_file is None and lookup_target:
            if provider is None:
                return None
            target_file = self._find_file(provider, cloud_dir, file_name)
        if target_file is None:
            if log_success:
                logger.debug(
                    f"网盘目标文件尚未就绪，暂不生成 STRM："
                    f"{str(cloud_dir).rstrip('/')}/{file_name}"
                )
            return None
        template_values = self._reference_values(target_file) or {}
        if not template_values_complete(template_values, self._required_template_variables):
            # 磁力路径：matched 文件来自 move 接口返回，模板变量里没有
            # pickcode 等（2026-11-18 秒速 5 厘米实测）；按最终文件名
            # 重新定位一次——目录清单里的文件带完整模板变量。
            # 刷新失败或仍不完整时走原来的路（write 会报模板错并记日志）。
            refreshed = self._refresh_strm_target_file(provider, cloud_dir, file_name)
            if refreshed is not None:
                refreshed_values = self._reference_values(refreshed) or {}
                if template_values_complete(refreshed_values, self._required_template_variables):
                    target_file = refreshed
                    template_values = refreshed_values
        try:
            strm_path, content = self._generator.write(
                local_root=eff_local_root,
                cloud_root=eff_cloud_root,
                cloud_dir=cloud_dir,
                file_name=file_name,
                template_values=template_values,
            )
            if log_success:
                logger.debug(f"STRM 已生成：{strm_path} -> {content}")
            # v1.31.0 根因修复：新生成后按“集”清理同目录旧兄弟 .strm
            # （+ 同主干 .nfo），只删本地指针文件，不动网盘视频；
            # 清理失败不影响本次生成。被清掉的旧兄弟同样登记屏蔽。
            cleanup = self._cleanup_fn or cleanup_sibling_strms
            try:
                deleted = cleanup(strm_path.parent, strm_path) or []
                for sibling in deleted:
                    note_strm_deleted(sibling, self._on_strm_deleted)
            except Exception as error:  # noqa: BLE001 - 清理失败不影响生成
                logger.warning(f"清理同集旧 STRM 失败：{strm_path}，{error}")
            # dev.18：单文件 STRM 写盘成功后立刻通知媒体服务器（Created），
            # 让 Emby 马上知道新文件；best-effort，绝不能影响本次生成结论。
            try:
                self._refresh_and_schedule_mediainfo([strm_path], "Created")
            except Exception as error:  # noqa: BLE001 - 通知失败不影响生成
                logger.debug(
                    f"STRM 生成后通知媒体服务器失败：{strm_path}，{error}",
                    exc_info=True,
                )
            return strm_path
        except (OSError, StrmTemplateError) as error:
            logger.error(f"生成 STRM 失败：{file_name}，原因：{error}")
            return None

    # -- 全量 / 增量 / 校验 --

    def _strm2_delegate(self) -> Any:
        """STRM2 启用且服务存在时统一委托；禁用保留旧目录对语义。"""
        service = getattr(self, "strm2_service", None)
        config = getattr(service, "config", None)
        if isinstance(config, Mapping) and not config.get("strm2_enabled", True):
            return None
        return service

    def rebuild_full(
            self,
            overwrite: bool = False,
            overwrite_mode: str = "smart",
            time_budget_seconds: float = 0.0,
            state_store: Any = None,
            cleanup_orphans: Optional[bool] = None,
            sweep_nfo: Optional[bool] = None,
            sweep_empty_dirs: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """STRM 全量重建：按目录 CID 遍历媒体库补齐（旧 ``rebuild_strm_files``）。

        dev.32：注入 STRM2 时直接转发到目录镜像全量；否则保留旧语义。

        ``time_budget_seconds > 0`` 时到点即保存断点退出（``interrupted=1``），
        下次运行从断点续扫；``state_store`` 默认取构造注入的。全量不清理
        孤儿 STRM。未启用/无生成器/无本地根/驱动未就绪时返回全 0 统计。

        #46 strm：``cleanup_orphans`` 开（默认关，可由构造默认值兜底）时，
        全量完成后复用 ``sweep_orphan_strms`` 清一次孤儿——期望集合取自
        本轮遍历到的全部云视频（记录型生成器）；断点中断（``interrupted``）
        时期望集合不完整，跳过清扫。完成后按新增/变化路径通知媒体服务器
        并触发媒体信息提取（只对新增/变化路径，超 500 改全库刷新）。

        dev.19（抄 115STRM）：配了全量目录对时，每个目录对就是一个云根+
        本地根，逐对遍历（旧单根 ``/`` 不再兜底全网盘）；全量完成且未中断、
        本轮无失败时，按 ``full_remove_unless*`` 做 remove_unless 清理
        （115STRM 语义：本地 .strm − 期望集合，占比超阈值先攒 3 个数据点
        看 CV 稳定性，见 ``utils/strm_export.remove_unless_strms``）。
        与 115STRM 不同的一点：115STRM 按每对本地根扫本地树，CSX 全量
        按本地总根扫、期望取各对并集——目录对之外的越界 .strm（如
        ``/strm/个人文件/``）才能进待删集合。``cleanup_orphans`` 等旧开关
        在目录对模式下不再生效（由新开关接管）。

        dev.23：期望集合取遍历累计的（含断点里攒下的旧期望），且
        remove_unless 只在“从头开始且未中断、全部对扫完”的轮次才跑；
        续扫完成轮跳过（stats["remove_unless_skipped"]="resumed"，
        并记一条明日志），中断轮同理（"interrupted"）。stats 里多
        ``expected_count``（累计期望数）与 ``resumed``（是否续扫）。
        """
        delegate = self._strm2_delegate()
        if delegate is not None:
            return delegate.full_scan()
        if not self._is_enabled():
            return dict(_EMPTY_STATS)
        provider = self._provider()
        if provider is None:
            return dict(_EMPTY_STATS)
        pairs = self._active_full_pairs()
        if pairs is None:
            return self._rebuild_full_single(
                provider, overwrite, time_budget_seconds, state_store,
                cleanup_orphans, sweep_nfo, sweep_empty_dirs,
                overwrite_mode=overwrite_mode,
            )
        stats: Dict[str, Any] = dict(_EMPTY_STATS)
        stats.update({"blacklisted": 0, "removed_unless": 0, "remove_unless_deferred": 0})
        expected_all: List[str] = []
        written_all: List[Path] = []
        interrupted = False
        resumed = False
        completed_pairs = []
        for local_root, cloud_root in pairs:
            recorder = _RecordingGenerator(self._generator)
            pair_stats = rebuild_full_tree(
                provider=provider,
                generator=recorder,
                local_root=local_root,
                cloud_root=cloud_root,
                video_extensions=self._video_extensions,
                reference_values=self._reference_values,
                overwrite=overwrite,
                overwrite_mode=overwrite_mode,
                interval_seconds=self._full_scan_interval_seconds,
                time_budget_seconds=time_budget_seconds,
                state_store=state_store if state_store is not None else self._state_store,
                generate_blacklist=self._generate_blacklist,
                progress=lambda pair_stats, _pair=(local_root, cloud_root): logger.info(
                    f"STRM 全量校准进度 [{_pair[0]} <- {_pair[1]}]："
                    f"目录 {pair_stats['directories']}，"
                    f"文件 {pair_stats['files']}，新增 {pair_stats['created']}，"
                    f"更新 {pair_stats['updated']}"
                ),
            )
            for key, value in pair_stats.items():
                if key == "interrupted":
                    if value:
                        interrupted = True
                        stats["interrupted"] = 1
                elif key == "pending_directories":
                    stats["pending_directories"] = (
                        stats.get("pending_directories", 0) + int(value or 0)
                    )
                elif key == "expected_paths":
                    continue
                elif isinstance(value, int):
                    stats[key] = stats.get(key, 0) + value
            if pair_stats.get("resumed"):
                resumed = True
            # dev.23：期望取遍历累计的（含断点里攒下的旧期望），不是
            # 只取本轮记录器的——续扫轮本轮只扫了后半段，拿本轮期望
            # 去比全量本地就是 17:12 的删法（448 比 12945）。
            pair_expected = pair_stats.get("expected_paths")
            if isinstance(pair_expected, list) and pair_expected:
                expected_all.extend(str(item) for item in pair_expected)
            else:
                expected_all.extend(
                    str(path.resolve()) for path in recorder.expected_paths
                )
            written_all.extend(recorder.written_paths)
            completed_pairs.append((local_root, cloud_root))
            logger.info(
                f"STRM 全量校准完成一对 [{local_root} <- {cloud_root}]："
                f"目录 {pair_stats.get('directories')}，"
                f"视频 {pair_stats.get('files')}，"
                f"新增 {pair_stats.get('created')}，"
                f"更新 {pair_stats.get('updated')}，"
                f"黑名单 {pair_stats.get('blacklisted', 0)}，"
                f"续扫 {bool(pair_stats.get('resumed'))}，"
                f"累计期望 {len(pair_expected) if isinstance(pair_expected, list) else len(recorder.expected_paths)}"
            )
        stats["expected_count"] = len(set(expected_all))
        stats["resumed"] = 1 if resumed else 0
        # 旧 strm 清理改为“按目录对独立判定”：只清理本轮完整扫完的目录对，
        # 不用整轮 resumed/interrupted 一刀切跳过；未扫完的对留给下一轮。
        # 这样单个目录对异常/续扫不会让其它已完成目录对的旧指针永久残留。
        skip_reason = ""
        if interrupted and not completed_pairs:
            skip_reason = "interrupted"
        elif resumed and not completed_pairs:
            skip_reason = "resumed"
        if self._full_remove_unless and completed_pairs:
            expected_resolved = {str(item) for item in expected_all}
            for local_root, cloud_root in completed_pairs:
                pair_local = str(Path(str(local_root)).resolve())
                if not Path(pair_local).is_dir():
                    continue
                prefix = pair_local.rstrip("/") + "/"
                expected_local = [
                    item for item in expected_resolved
                    if item == pair_local or item.startswith(prefix)
                ]
                outcome = remove_unless_strms(
                    pair_local,
                    expected_local,
                    history_store=self._remove_unless_store(),
                    history_key=self._remove_unless_history_key(
                        "full", [format_sync_pair(local_root, cloud_root)],
                    ),
                    scope="full",
                    max_threshold=self._full_remove_unless_max_threshold,
                    stable_threshold=self._full_remove_unless_stable_threshold,
                    delete_related_files=self._full_remove_unless_file,
                    delete_empty_dirs=self._full_remove_unless_dir,
                    has_failures=bool(stats.get("errors")) or interrupted or resumed,
                    dry_run=self._cleanup_confirm_mode != "none",
                )
                stats["removed_unless"] = (
                    stats.get("removed_unless", 0)
                    + len(outcome.get("deleted") or [])
                )
                if outcome.get("deferred"):
                    stats["remove_unless_deferred"] = 1
                self._apply_cleanup_results(outcome.get("deleted") or [], scope="full")
        if (
            self._full_remove_unless
            and not skip_reason
            and not interrupted
            and not resumed
        ):
            # 保留旧语义：干净的全量轮仍清一次“所有目录对之外的越界 .strm”
            # （如 /strm/个人文件/、错镜像目录）。按对清理只清各对自家的
            # 根目录，不能覆盖这类越界文件。
            outcome = remove_unless_strms(
                self._local_root,
                expected_all,
                history_store=self._remove_unless_store(),
                history_key=self._remove_unless_history_key(
                    "full-global",
                    [format_sync_pair(local, cloud) for local, cloud in pairs],
                ),
                scope="full-global",
                max_threshold=self._full_remove_unless_max_threshold,
                stable_threshold=self._full_remove_unless_stable_threshold,
                delete_related_files=self._full_remove_unless_file,
                delete_empty_dirs=self._full_remove_unless_dir,
                has_failures=bool(stats.get("errors")),
                dry_run=self._cleanup_confirm_mode != "none",
            )
            stats["removed_unless"] = (
                stats.get("removed_unless", 0)
                + len(outcome.get("deleted") or [])
            )
            if outcome.get("deferred"):
                stats["remove_unless_deferred"] = 1
            self._apply_cleanup_results(outcome.get("deleted") or [], scope="full")
        elif self._full_remove_unless and skip_reason:
            # dev.23：本轮不跑 remove_unless 的原因记一条明日志，
            # 下次复盘不用猜（17:12 就是缺这条）。
            stats["remove_unless_skipped"] = skip_reason
            if skip_reason == "resumed":
                logger.warning(
                    "STRM 全量校准：本轮为断点续扫（resumed），期望集合"
                    f"只覆盖本轮续到的部分（累计 {stats['expected_count']} 个），"
                    "跳过 remove_unless 清理；下次从头全量完成后再清理"
                )
            else:
                logger.warning(
                    "STRM 全量校准：本轮未完成（interrupted），期望集合"
                    f"不完整（累计 {stats['expected_count']} 个），"
                    "跳过 remove_unless 清理"
                )
        if written_all:
            self._refresh_and_schedule_mediainfo(written_all, "Created")
        return stats

    def _rebuild_full_single(
            self,
            provider: Any,
            overwrite: bool,
            time_budget_seconds: float,
            state_store: Any,
            cleanup_orphans: Optional[bool],
            sweep_nfo: Optional[bool],
            sweep_empty_dirs: Optional[bool],
            overwrite_mode: str = "smart",
    ) -> Dict[str, Any]:
        """旧单根全量（dev.18 行为原样保留：目录对未配时走这里）。"""
        recorder = _RecordingGenerator(self._generator)
        stats = rebuild_full_tree(
            provider=provider,
            generator=recorder,
            local_root=self._local_root,
            cloud_root=self._cloud_root,
            video_extensions=self._video_extensions,
            reference_values=self._reference_values,
            overwrite=overwrite,
            overwrite_mode=overwrite_mode,
            interval_seconds=self._full_scan_interval_seconds,
            time_budget_seconds=time_budget_seconds,
            state_store=state_store if state_store is not None else self._state_store,
            # dev.19：黑名单全局生效，旧单根下也拦新生成。
            generate_blacklist=self._generate_blacklist,
            progress=lambda stats: logger.info(
                f"STRM 全量校准进度：目录 {stats['directories']}，"
                f"文件 {stats['files']}，新增 {stats['created']}，"
                f"更新 {stats['updated']}"
            ),
        )
        do_cleanup = (
            self._cleanup_orphans_on_full_scan
            if cleanup_orphans is None else bool(cleanup_orphans)
        )
        do_sweep_nfo = self._sweep_nfo if sweep_nfo is None else bool(sweep_nfo)
        do_sweep_empty = (
            self._sweep_empty_dirs
            if sweep_empty_dirs is None else bool(sweep_empty_dirs)
        )
        # dev.23：续扫轮的期望只有本批（断点里攒下的旧期望在
        # stats["expected_paths"] 里），清扫必须用累计期望、且只有
        # 从头开始且未中断的轮次才跑——与目录对模式的 remove_unless
        # 门禁同款（17:12 机制）。
        if do_cleanup and not stats.get("interrupted") and not stats.get("resumed"):
            try:
                accumulated = stats.get("expected_paths")
                swept = sweep_orphan_strms(
                    self._generator,
                    self._local_root,
                    self._cloud_root,
                    [str(item) for item in accumulated]
                    if isinstance(accumulated, list) and accumulated
                    else [str(path.resolve()) for path in recorder.expected_paths],
                    delete_nfo=do_sweep_nfo,
                    delete_empty_dirs=do_sweep_empty,
                )
            except Exception as error:  # noqa: BLE001 - 清扫失败不影响全量结论
                swept = []
                logger.debug(f"全量后孤儿清扫异常（忽略）：{error}", exc_info=True)
            if swept:
                stats["orphans"] = len(swept)
                for path in swept:
                    note_strm_deleted(path, self._on_strm_deleted)
        elif do_cleanup and stats.get("resumed"):
            logger.warning(
                "STRM 全量校准：本轮为断点续扫（resumed），期望集合"
                "只覆盖本轮续到的部分，跳过全量后孤儿清扫"
            )
        if recorder.written_paths:
            self._refresh_and_schedule_mediainfo(recorder.written_paths, "Created")
        return stats

    def rebuild_incremental(
            self, timeout_seconds: float = DEFAULT_INCREMENT_TIMEOUT_SECONDS,
    ) -> Dict[str, int]:
        """STRM 增量：导出目录树比对补缺失 + 孤儿清扫（旧 ``rebuild_strm_increment_by_tree``）。

        导出失败/无导出能力时降级为逐目录遍历（返回含 ``fallback_to_scan=1``）。
        未启用/无生成器/无本地根/驱动未就绪时返回全 0 统计。

        #46 strm：完成后按新增/变化路径通知媒体服务器并触发媒体信息提取
        （只对新增/变化路径，超 500 改全库刷新）。孤儿清扫仍在增量内部
        （默认口径，不动）。

        dev.19（抄 115STRM）：配了增量目录对时逐对增量（导出树、降级遍历
        都以每对的云根/本地根为准）；内部孤儿清扫关掉，改由每对跑完后按
        ``increment_remove_unless*`` 做 remove_unless 清理（与 115STRM
        增量同款：按对分键、阈值+CV，见 ``utils/strm_export``）。未配时
        走旧单根。
        """
        delegate = self._strm2_delegate()
        if delegate is not None:
            return delegate.increment_scan()
        if not self._is_enabled():
            return dict(_EMPTY_INCREMENT_STATS)
        provider = self._provider()
        if provider is None:
            return dict(_EMPTY_INCREMENT_STATS)
        pairs = self._active_increment_pairs()
        if pairs is None:
            return self._rebuild_incremental_single(provider, timeout_seconds)
        stats: Dict[str, int] = dict(_EMPTY_INCREMENT_STATS)
        stats.update({"blacklisted": 0, "removed_unless": 0, "remove_unless_deferred": 0})
        written_all: List[Path] = []
        for local_root, cloud_root in pairs:
            recorder = _RecordingGenerator(self._generator)
            pair_stats = rebuild_incremental_tree(
                provider=provider,
                generator=recorder,
                local_root=local_root,
                cloud_root=cloud_root,
                video_extensions=self._video_extensions,
                reference_values=self._reference_values,
                timeout_seconds=timeout_seconds,
                exporter=self._exporter,
                client=self._client(),
                rate_limiter=self._rate_limiter(),
                client_getter=self._client_getter,
                progress=lambda pair_stats, _pair=(local_root, cloud_root): logger.info(
                    f"STRM 增量进度 [{_pair[0]} <- {_pair[1]}]："
                    f"新增 {pair_stats['created']}，"
                    f"已检查 {pair_stats['files']} 个视频"
                ),
                on_strm_deleted=(
                    (lambda path: note_strm_deleted(path, self._on_strm_deleted))
                    if self._on_strm_deleted is not None else None
                ),
                generate_blacklist=self._generate_blacklist,
                # 目录对模式下内部清扫关掉，改由下面的 remove_unless 统一清理。
                cleanup_orphans=False,
            )
            for key, value in pair_stats.items():
                if key == "fallback_to_scan":
                    if value:
                        stats["fallback_to_scan"] = 1
                elif isinstance(value, int):
                    stats[key] = stats.get(key, 0) + value
            written_all.extend(recorder.written_paths)
            if self._increment_remove_unless:
                outcome = remove_unless_strms(
                    local_root,
                    [str(path.resolve()) for path in recorder.expected_paths],
                    history_store=self._remove_unless_store(),
                    history_key=self._remove_unless_history_key(
                        "increment", [format_sync_pair(local_root, cloud_root)],
                    ),
                    scope="increment",
                    max_threshold=self._increment_remove_unless_max_threshold,
                    stable_threshold=self._increment_remove_unless_stable_threshold,
                    delete_related_files=self._increment_remove_unless_file,
                    delete_empty_dirs=self._increment_remove_unless_dir,
                    has_failures=bool(pair_stats.get("errors")),
                    dry_run=self._cleanup_confirm_mode != "none",
                )
                stats["removed_unless"] = (
                    stats.get("removed_unless", 0) + len(outcome.get("deleted") or [])
                )
                if outcome.get("deferred"):
                    stats["remove_unless_deferred"] = 1
                self._apply_cleanup_results(outcome.get("deleted") or [], scope="full")
        if written_all:
            self._refresh_and_schedule_mediainfo(written_all, "Created")
        return stats

    def _rebuild_incremental_single(
            self, provider: Any, timeout_seconds: float,
    ) -> Dict[str, int]:
        """旧单根增量（dev.18 行为原样保留：目录对未配时走这里）。"""
        recorder = _RecordingGenerator(self._generator)
        stats = rebuild_incremental_tree(
            provider=provider,
            generator=recorder,
            local_root=self._local_root,
            cloud_root=self._cloud_root,
            video_extensions=self._video_extensions,
            reference_values=self._reference_values,
            timeout_seconds=timeout_seconds,
            exporter=self._exporter,
            client=self._client(),
            rate_limiter=self._rate_limiter(),
            client_getter=self._client_getter,
            progress=lambda stats: logger.info(
                f"STRM 增量进度：新增 {stats['created']}，"
                f"已检查 {stats['files']} 个视频"
            ),
            on_strm_deleted=(
                (lambda path: note_strm_deleted(path, self._on_strm_deleted))
                if self._on_strm_deleted is not None else None
            ),
            # dev.19：黑名单全局生效，旧单根下也拦新生成。
            generate_blacklist=self._generate_blacklist,
        )
        if recorder.written_paths:
            self._refresh_and_schedule_mediainfo(recorder.written_paths, "Created")
        return stats

    def verify(
            self, timeout_seconds: float = DEFAULT_INCREMENT_TIMEOUT_SECONDS,
    ) -> Dict[str, int]:
        """校验 STRM 有效性（只校验不写，旧实现无独立入口，由增量比对派生）。

        导出树（或递归列目录）vs 本地 ``.strm`` 集合：``missing`` 是云端有、
        本地缺的；``orphans`` 是本地有、云端已无的；``invalid`` 是内容读不到
        pickcode/分享 id 的；``guard_blocked=1`` 表示孤儿比例超 30% 且
        样本 ≥20（此时孤儿数仅供参考，不应直接批量删除）。
        """
        if not self._is_enabled():
            return {
                "checked": 0, "files": 0, "missing": 0, "orphans": 0,
                "invalid": 0, "guard_blocked": 0, "errors": 1,
            }
        provider = self._provider()
        if provider is None:
            return {
                "checked": 0, "files": 0, "missing": 0, "orphans": 0,
                "invalid": 0, "guard_blocked": 0, "errors": 1,
            }
        pairs = self._active_union_pairs()
        if pairs is None:
            return verify_strm_tree(
                provider=provider,
                generator=self._generator,
                local_root=self._local_root,
                cloud_root=self._cloud_root,
                video_extensions=self._video_extensions,
                exporter=self._exporter,
                client=self._client(),
                rate_limiter=self._rate_limiter(),
                client_getter=self._client_getter,
                timeout_seconds=timeout_seconds,
            )
        # dev.19：配了目录对时逐对校验后汇总（只读，不写盘、不删文件）。
        total: Dict[str, int] = {
            "checked": 0, "files": 0, "missing": 0, "orphans": 0,
            "invalid": 0, "guard_blocked": 0, "errors": 0,
        }
        for local_root, cloud_root in pairs:
            pair_stats = verify_strm_tree(
                provider=provider,
                generator=self._generator,
                local_root=local_root,
                cloud_root=cloud_root,
                video_extensions=self._video_extensions,
                exporter=self._exporter,
                client=self._client(),
                rate_limiter=self._rate_limiter(),
                client_getter=self._client_getter,
                timeout_seconds=timeout_seconds,
            )
            for key, value in pair_stats.items():
                if key == "guard_blocked":
                    if value:
                        total["guard_blocked"] = 1
                elif isinstance(value, int):
                    total[key] = total.get(key, 0) + value
        return total

    # -- 分享 / 迁移 --

    def generate_share_strm(
            self,
            share_url: str,
            save_path: str = "",
            overwrite: bool = False,
            min_file_size: Optional[int] = None,
            organize_after_generate: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """把 115 分享内的视频直接生成 STRM（不转存，不占网盘空间）。

        旧 ``StrmOpsMixin.generate_share_strm`` 语义：STRM 内容指向本插件
        ``/redirect`` 端点（分享参数 ``share_code / receive_code / id``）；
        写完按 Created/Modified 通知媒体服务器。

        #46 strm：
        - ``min_file_size``（字节，默认取构造值，0=不限）：小于门槛的文件
          不生成，计入 ``skipped_min_size``（原版 CompareMinSize 同款）；
        - 生成成功的文件登记分享缓存
          ``{share_code:receive_code:id} → {size, sha1}``（供 MP 整理
          覆盖判断 TransferOverwriteCheck 查真实大小）；
        - ``organize_after_generate``（默认关）开时，生成后把新增/更新的
          .strm 交给 ``organize_hook`` 入 MP 整理队列（纯本地逻辑）；
        - 媒体服务器刷新成功后按新增/更新路径触发 Emby 媒体信息提取。
        """
        share_service = self._share_service
        if share_service is None or not hasattr(share_service, "resolve_share_download_link"):
            raise RuntimeError("当前网盘不支持分享 STRM")
        if self._generator is None:
            raise RuntimeError("STRM 生成未启用，请先在设置中开启并配置基础地址")
        share_url = str(share_url or "").strip()
        if not share_url:
            raise ValueError("请填写 115 分享链接（含提取码）")
        info = share_service.extract_share_info(share_url)
        share_code = str(info.get("share_code") or "")
        receive_code = str(info.get("receive_code") or "")
        if not share_code or not receive_code:
            raise ValueError("分享链接解析失败，请确认链接与提取码完整")
        root = str(save_path or self._local_root or "").strip()
        if not root:
            raise ValueError("未配置本地资源目录，请指定 save_path")
        files = share_service.list_share_files(share_url, max_depth=10) or []
        size_threshold = (
            self._min_file_size if min_file_size is None
            else max(0, int(min_file_size or 0))
        )
        skipped_min_size = 0
        if size_threshold > 0:
            kept: List[Any] = []
            for item in files:
                size = item.get("size") if isinstance(item, dict) else None
                try:
                    size_value = int(size) if size is not None else 0
                except (TypeError, ValueError):
                    size_value = 0
                if size_value and size_value < size_threshold:
                    skipped_min_size += 1
                    continue
                kept.append(item)
            files = kept
        file_meta = {
            str(item.get("id") or ""): item
            for item in files if isinstance(item, dict)
        }
        base_url = str(getattr(self._generator, "base_url", "") or "").rstrip("/")
        planned, skipped = plan_share_strm_files(
            root, files, base_url, share_code, receive_code,
        )
        skipped += skipped_min_size
        target_root = Path(root)
        created = updated = 0
        sample: List[Dict[str, Any]] = []
        created_paths: List[Path] = []
        updated_paths: List[Path] = []
        for target, content in planned:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                existed = target.exists()
                if existed and not overwrite:
                    skipped += 1
                    continue
                target.write_text(content, encoding="utf-8")
            except OSError as error:
                logger.warning(f"分享 STRM 写入失败：{target}（{error}）")
                skipped += 1
                continue
            parsed = parse_share_strm_content(content)
            if parsed is not None:
                meta = file_meta.get(parsed["file_id"], {}) or {}
                try:
                    self._get_share_cache().register(
                        parsed["share_code"], parsed["receive_code"],
                        parsed["file_id"],
                        size=meta.get("size"), sha1=str(meta.get("sha1") or ""),
                    )
                except Exception as error:  # noqa: BLE001 - 缓存登记失败不影响生成
                    logger.debug(f"分享缓存登记失败：{target}（{error}）")
            if existed:
                updated += 1
                updated_paths.append(target)
            else:
                created += 1
                created_paths.append(target)
            if len(sample) < 3:
                sample.append({"path": str(target), "content": content})
        refreshed: Dict[str, Any] = {}
        changed_paths = created_paths + updated_paths
        if created_paths:
            refreshed = self._refresh_media_servers(created_paths, "Created")
        if updated_paths:
            refreshed = self._refresh_media_servers(updated_paths, "Modified") or refreshed
        mediainfo_scheduled = 0
        if changed_paths and refreshed:
            mediainfo_scheduled = self._schedule_mediainfo(changed_paths, refreshed)
        organize_result: Dict[str, Any] = {}
        do_organize = (
            organize_after_generate
            if organize_after_generate is not None
            else False
        )
        if do_organize and changed_paths and self._organize_hook is not None:
            try:
                organize_result = dict(
                    self._organize_hook(list(changed_paths), share_code) or {}
                )
            except Exception as error:  # noqa: BLE001 - 入整理队列失败不影响生成结论
                logger.warning(f"分享 STRM 入 MP 整理队列失败：{error}")
                organize_result = {"success": False, "message": str(error)}
        logger.info(
            f"分享 STRM 生成完成：{share_code} 新增 {created} / 更新 {updated} "
            f"/ 跳过 {skipped}（小于门槛 {skipped_min_size}），目录={root}，"
            f"媒体库刷新={refreshed or '未触发'}，媒体信息触发={mediainfo_scheduled}"
        )
        return {
            "share_code": share_code,
            "receive_code": receive_code,
            "path": str(target_root),
            "created": created,
            "updated": updated,
            "skipped": skipped,
            "skipped_min_size": skipped_min_size,
            "sample": sample,
            "media_refresh": refreshed,
            "mediainfo_scheduled": mediainfo_scheduled,
            "organize": organize_result,
        }

    def delete_share_strm_files(
            self,
            paths: Iterable[Any],
            *,
            delete_nfo: bool = False,
            delete_empty_dirs: bool = False,
            root: str = "",
    ) -> Dict[str, Any]:
        """删除一批分享 STRM 的唯一实现（clean_share_strm 与失效清理共用）。

        只删本地指针文件，不动网盘视频；每条删掉的 .strm 都经
        ``on_strm_deleted`` 登记删除屏蔽（防 v1.31.6 Emby 深度删除连锁）。
        ``delete_nfo`` 开时顺带删同主干 .nfo/.jpg；``delete_empty_dirs``
        开时顺带删删空后的父目录（只删到 ``root``/本地根为止）。
        返回 ``{removed, missing, errors, removed_paths}``。
        """
        removed = missing = errors = 0
        removed_paths: List[Path] = []
        stop = Path(str(root or self._local_root or "")).resolve() \
            if (root or self._local_root) else None
        for raw in paths or []:
            target = Path(str(raw or ""))
            if not str(raw or "").strip():
                missing += 1
                continue
            try:
                if target.exists():
                    target.unlink()
                    note_strm_deleted(target, self._on_strm_deleted)
                    removed += 1
                    removed_paths.append(target)
                    if delete_nfo:
                        for suffix in (".nfo", ".jpg", ".jpeg"):
                            companion = target.with_suffix(suffix)
                            if companion.is_file():
                                try:
                                    companion.unlink()
                                except OSError as error:  # noqa: BLE001
                                    logger.debug(
                                        f"分享 STRM 关联文件删除失败：{companion}（{error}）"
                                    )
                    if delete_empty_dirs and stop is not None:
                        try:
                            current = target.parent.resolve()
                        except OSError:
                            current = None
                        while current is not None and current != stop \
                                and stop in current.parents:
                            try:
                                current.rmdir()
                            except OSError:
                                break
                            current = current.parent
                else:
                    missing += 1
            except OSError as error:
                errors += 1
                logger.warning(f"分享 STRM 删除失败：{target}（{error}）")
        return {
            "removed": removed,
            "missing": missing,
            "errors": errors,
            "removed_paths": removed_paths,
        }

    def apply_transfer_overwrite_check(self, event_data: Any) -> None:
        """MP 整理覆盖判断（TransferOverwriteCheck）时提供真实大小。

        #46 strm：MP v3 有 TransferOverwriteCheck 事件（见
        ``app/schemas/event.py`` 的 TransferOverwriteCheckEventData）。
        整理 .strm 文件时，MP 只能看到指针文件本身的大小（约 100 字节），
        size 模式比较会失真；这里按 .strm 内容里的分享三元组查分享缓存，
        把源/目标文件的真实网盘大小填回 ``source_size`` / ``target_size``，
        不直接给覆盖决策（``overwrite`` 保持 None，仍由 MP 的比较逻辑定）。
        查不到缓存时不改任何字段。永不抛错。
        """
        try:
            data = event_data
            fileitem = getattr(data, "fileitem", None)
            if isinstance(data, dict):
                fileitem = data.get("fileitem")
            target_item = getattr(data, "target_item", None)
            if isinstance(data, dict):
                target_item = data.get("target_item")
            source_size = self._share_file_size(fileitem)
            if source_size is not None:
                self._set_event_field(data, "source_size", source_size)
                self._set_event_field(data, "source", "CloudSubscribeX 分享缓存")
                self._set_event_field(
                    data, "reason", "源文件为分享 STRM，按网盘真实大小比较",
                )
            target_size = self._share_file_size(target_item)
            if target_size is not None:
                self._set_event_field(data, "target_size", target_size)
        except Exception as error:  # noqa: BLE001 - 覆盖判断是旁路，绝不抛错
            logger.debug(f"分享 STRM 覆盖大小检查失败：{error}")

    def _share_file_size(self, fileitem: Any) -> Optional[int]:
        """读 .strm 内容查分享缓存，返回网盘真实大小；查不到返回 None。"""
        if fileitem is None:
            return None
        path = getattr(fileitem, "path", None)
        if path is None and isinstance(fileitem, dict):
            path = fileitem.get("path")
        name = getattr(fileitem, "name", None) or ""
        if path is None and not str(name or "").lower().endswith(".strm"):
            return None
        if path is not None and not str(path).lower().endswith(".strm"):
            return None
        if path is None:
            return None
        try:
            content = Path(str(path)).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return None
        parsed = parse_share_strm_content(content)
        if parsed is None:
            return None
        entry = self._get_share_cache().lookup(
            parsed["share_code"], parsed["receive_code"], parsed["file_id"],
        )
        if not entry:
            return None
        try:
            size = int(entry.get("size") or 0)
        except (TypeError, ValueError):
            return None
        return size if size > 0 else None

    @staticmethod
    def _set_event_field(event_data: Any, name: str, value: Any) -> None:
        try:
            setattr(event_data, name, value)
        except Exception:  # noqa: BLE001 - dict 形态的事件数据改键
            if isinstance(event_data, dict):
                event_data[name] = value

    def clean_share_strm(
            self,
            share_url: str,
            save_path: str = "",
    ) -> Dict[str, Any]:
        """删除某个分享链接生成的 STRM（只删 .strm，不碰原片与目录）。

        旧 ``StrmOpsMixin.clean_share_strm`` 语义：删后逐条登记删除屏蔽
        （防 Emby 深度删除连锁），并通知媒体服务器 Deleted。
        """
        share_service = self._share_service
        if share_service is None or not hasattr(share_service, "resolve_share_download_link"):
            raise RuntimeError("当前网盘不支持分享 STRM")
        share_url = str(share_url or "").strip()
        if not share_url:
            raise ValueError("请填写 115 分享链接（含提取码）")
        info = share_service.extract_share_info(share_url)
        share_code = str(info.get("share_code") or "")
        receive_code = str(info.get("receive_code") or "")
        if not share_code or not receive_code:
            raise ValueError("分享链接解析失败，请确认链接与提取码完整")
        root = str(save_path or self._local_root or "").strip()
        if not root:
            raise ValueError("未配置本地资源目录，请指定 save_path")
        files = share_service.list_share_files(share_url, max_depth=10) or []
        planned, _skipped = plan_share_strm_files(
            root, files, "http://placeholder.invalid", share_code, receive_code,
        )
        deleted = self.delete_share_strm_files(
            [target for target, _content in planned],
        )
        removed_paths = deleted.get("removed_paths") or []
        refreshed = (
            self._refresh_media_servers(removed_paths, "Deleted")
            if removed_paths else {}
        )
        mediainfo_scheduled = 0
        if removed_paths and refreshed:
            mediainfo_scheduled = self._schedule_mediainfo(removed_paths, refreshed)
        logger.info(
            f"分享 STRM 清理完成：{share_code} 删除 {deleted.get('removed', 0)} / "
            f"不存在 {deleted.get('missing', 0)}，目录={root}，"
            f"媒体库刷新={refreshed or '未触发'}，"
            f"媒体信息触发={mediainfo_scheduled}"
        )
        return {
            "share_code": share_code,
            "path": str(Path(root)),
            "removed": deleted.get("removed", 0),
            "missing": deleted.get("missing", 0),
            "errors": deleted.get("errors", 0),
            "media_refresh": refreshed,
            "mediainfo_scheduled": mediainfo_scheduled,
        }

    def migrate_legacy_strm(
            self, root: str = "", dry_run: bool = False,
    ) -> Dict[str, Any]:
        """把 P115StrmHelper 生成的 STRM 改写成本插件端点（保留查询参数）。

        旧 ``StrmOpsMixin.migrate_legacy_strm`` 语义：只换 URL 前缀
        （``P115StrmHelper/redirect_url`` → ``CloudSubscribeX/redirect``）；
        改写过的按 Modified 通知媒体服务器。
        """
        target_root = str(root or self._local_root or "").strip()
        if not target_root:
            raise ValueError("未配置本地资源目录，请指定 root")
        scanned = migrated = skipped = failed = 0
        migrated_paths: List[Path] = []
        for path in iter_strm_files(target_root):
            scanned += 1
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
            except OSError as error:
                failed += 1
                logger.warning(f"读取 STRM 失败：{path}（{error}）")
                continue
            new_content = migrate_strm_content(content)
            if new_content is None:
                skipped += 1
                continue
            if not dry_run:
                try:
                    path.write_text(new_content, encoding="utf-8")
                except OSError as error:
                    failed += 1
                    logger.warning(f"改写 STRM 失败：{path}（{error}）")
                    continue
            migrated += 1
            migrated_paths.append(path)
        refreshed = {} if (dry_run or not migrated_paths) else (
            self._refresh_media_servers(migrated_paths, "Modified")
        )
        mediainfo_scheduled = 0
        if migrated_paths and refreshed:
            mediainfo_scheduled = self._schedule_mediainfo(migrated_paths, refreshed)
        logger.info(
            f"旧 STRM 迁移完成：{'预演' if dry_run else '执行'} 扫描 {scanned} / "
            f"改写 {migrated} / 跳过 {skipped} / 失败 {failed}，目录={target_root}，"
            f"媒体信息触发={mediainfo_scheduled}"
        )
        return {
            "path": str(Path(target_root)),
            "scanned": scanned,
            "migrated": migrated,
            "skipped": skipped,
            "failed": failed,
            "dry_run": dry_run,
            "media_refresh": refreshed,
            "mediainfo_scheduled": mediainfo_scheduled,
        }
