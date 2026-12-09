"""SyncHandler 初始化：宿主句柄、云盘、批量参数、升级规则与缓存。"""

from __future__ import annotations

import threading
from concurrent.futures import Future
from typing import Any, Dict, List, Optional, Tuple

from app.log import logger
from app.schemas.types import NotificationType



class SyncHandlerInitMixin:
    def _init_host_handles(self, cloud_drive, search_handler, subscribe_handler, chain):
            """Phase 5 第 3 项（v1.20.0）：宿主句柄：网盘/搜索/订阅处理器与 MediaChain，缺省时从插件上取。原 __init__ 第 213-233 行原样搬移，行为不变。"""
            self._cloud_drive = (
                cloud_drive
                if cloud_drive is not None
                else getattr(self._plugin, "_cloud_drive", None) if self._plugin else None
            )
            self._search_handler = (
                search_handler
                if search_handler is not None
                else getattr(self._plugin, "_search_handler", None) if self._plugin else None
            )
            self._subscribe_handler = (
                subscribe_handler
                if subscribe_handler is not None
                else getattr(self._plugin, "_subscribe_handler", None) if self._plugin else None
            )
            self._chain = (
                chain
                if chain is not None
                else getattr(self._plugin, "chain", None) if self._plugin else None
            )

    def _init_organize_flags(self, get_val):
            """Phase 5 第 3 项（v1.20.0）：整理与转存开关：整理后整理、离线超时、跨盘开关与媒体类型、网盘注册表。原 __init__ 第 234-259 行原样搬移，行为不变。
            v1.30.0 阶段 4：organize_after_transfer 已退役（转存后整理恒开），
            这里不再读配置，直接恒为 True。"""
            self._organize_after_transfer = True
            self._mp_organize_after_share_save = bool(
                get_val("mp_organize_after_share_save", True)
            )
            self._organize_subtitles = bool(get_val("organize_subtitles", True))
            self._subtitle_traditional_to_simplified = bool(
                get_val("subtitle_traditional_to_simplified", False)
            )
            offline_timeout = get_val("offline_timeout", 30)
            self._offline_timeout = max(10, min(int(offline_timeout or 30), 1440)) * 60
            self._OFFLINE_TIMEOUT = self._offline_timeout
            self._cross_transfer_enabled = bool(get_val("cross_transfer_enabled", False))
            cross_media_types = get_val("cross_transfer_media_types", ("movie", "tv"))
            self._cross_transfer_media_types = {
                self.resource_transfer._normalize_cross_transfer_media_type(value)
                for value in (cross_media_types or ("movie", "tv"))
            }
            self._cloud_drive_registry = get_val(
                "cloud_drive_registry",
                getattr(self._plugin, "_cloud_drive_registry", None) if self._plugin else None
            )
            self._transfer_service = get_val(
                "transfer_service",
                getattr(self._plugin, "_transfer_service", None) if self._plugin else None
            )

    def _init_cloud_services(self):
            from ...core.cloud import CloudDriveCapability
            """Phase 5 第 3 项（v1.20.0）：网盘能力服务：按 CloudDriveCapability 向当前网盘取 12 个可选服务。原 __init__ 第 260-296 行原样搬移，行为不变。"""
            self._cloud_auth = self._optional_cloud_service(
                CloudDriveCapability.AUTHENTICATION
            )
            self._cloud_account = self._optional_cloud_service(
                CloudDriveCapability.ACCOUNT
            )
            self._share_transfer = self._optional_cloud_service(
                CloudDriveCapability.SHARE_TRANSFER
            )
            self._offline_download = self._optional_cloud_service(
                CloudDriveCapability.OFFLINE_DOWNLOAD
            )
            self._cloud_directories = self._optional_cloud_service(
                CloudDriveCapability.DIRECTORY_READ
            )
            self._cloud_query = self._optional_cloud_service(
                CloudDriveCapability.FILE_QUERY
            )
            self._cloud_mutations = self._optional_cloud_service(
                CloudDriveCapability.FILE_MUTATION
            )
            self._checksum_rename = self._optional_cloud_service(
                CloudDriveCapability.CHECKSUM_RENAME
            )
            self._cloud_batch_mutations = self._optional_cloud_service(
                CloudDriveCapability.BATCH_FILE_MUTATION
            )
            self._playback_reference = self._optional_cloud_service(
                CloudDriveCapability.PLAYBACK_REFERENCE
            )
            self._offline_tasks = self._optional_cloud_service(
                CloudDriveCapability.OFFLINE_TASKS
            )
            self._cloud_upload = self._optional_cloud_service(
                CloudDriveCapability.LOCAL_UPLOAD
            )

    def _init_batch_limits(self, get_val):
            from ...utils.cache import create_platform_ttl_cache
            """Phase 5 第 3 项（v1.20.0）：批量与风控：每批数量/间隔、风控冷却、离线黑名单。原 __init__ 第 297-319 行原样搬移，行为不变。"""
            transfer_task_batch_size = get_val("transfer_task_batch_size", 50)
            self._transfer_task_batch_size = max(
                1, min(int(transfer_task_batch_size or 50), 1000)
            )
            policy = self._cloud_drive.policy if self._cloud_drive else None
            configured_batch_size = max(1, int(get_val("batch_size", 20) or 1))
            self._batch_size = min(
                configured_batch_size,
                policy.max_batch_size if policy and policy.supports_batch else configured_batch_size,
            )
            self._batch_interval = max(0.0, min(float(get_val("batch_interval", 3) or 0), 60.0))
            transfer_risk_cooldown = get_val("transfer_risk_cooldown", 1800)
            self._transfer_risk_cooldown = max(
                60, min(int(transfer_risk_cooldown or 1800), 86400)
            )
            self._share_transfer_risk_lock = threading.Lock()
            self._share_transfer_blocked_until: Dict[str, float] = {}
            self._offline_blacklist = create_platform_ttl_cache(
                "offline_blacklist",
                ttl=86400,
                maxsize=10000,
            )
            self._skip_other_season_dirs = bool(get_val("skip_other_season_dirs", True))

    def _init_plugin_callbacks(self, get_val):
            """Phase 5 第 3 项（v1.20.0）：插件回调：通知、取数/存数、停止信号、任务更新等宿主回调。原 __init__ 第 320-363 行原样搬移，行为不变。"""
            self._notify = bool(get_val("notify", False))
            self._notification_type = get_val("notification_type", NotificationType.Plugin)

            self._post_message = get_val(
                "post_message_func",
                getattr(self._plugin, "post_message", None) if self._plugin else None
            )
            self._get_data = get_val(
                "get_data_func",
                getattr(self._plugin, "get_data", None) if self._plugin else None
            )
            self._save_data = get_val(
                "save_data_func",
                getattr(self._plugin, "save_data", None) if self._plugin else None
            )
            self._should_stop = get_val(
                "should_stop",
                getattr(self._plugin, "_stop_requested", None) if self._plugin else None
            )
            self._offline_pending_changed = get_val(
                "offline_pending_changed",
                getattr(self._plugin, "_update_offline_monitor", None) if self._plugin else None
            )
            self._history_changed = get_val(
                "history_changed",
                getattr(self._plugin, "_mark_history_changed", None) if self._plugin else None
            )
            self._file_finalized = get_val(
                "file_finalized",
                getattr(self._plugin, "_on_file_finalized", None) if self._plugin else None
            )
            self._task_update = get_val(
                "task_update",
                getattr(self._plugin, "_update_sync_task", None) if self._plugin else None
            )
            self._postprocess_task_update = get_val(
                "postprocess_task_update",
                getattr(self._plugin, "_update_postprocess_task", None) if self._plugin else None
            )
            self._task_context = get_val(
                "task_context",
                getattr(self._plugin, "_current_task_context", None) if self._plugin else None
            )

    def _init_upgrade_rules(self, get_val):
            from ...utils.strm import resolve_local_resource_path
            """Phase 5 第 3 项（v1.20.0）：洗版与判重规则：自愈间隔、洗版开关/订阅/模式、集数判重、画质偏好、本地路径与分类目录。原 __init__ 第 364-395 行原样搬移，行为不变。"""
            self._self_heal_interval = get_val("self_heal_interval", 10)
            self._enable_cloud_upgrade = bool(get_val("enable_cloud_upgrade", False))
            self._enable_pt_upgrade = bool(get_val("enable_pt_upgrade", False))
            if self._enable_pt_upgrade and not self._cloud_upload:
                logger.warning("PT洗版已启用，但当前网盘不支持本地文件上传")
            upgrade_sub_ids = get_val("upgrade_subscribe_ids", None)
            self._upgrade_subscribe_ids = list(upgrade_sub_ids or [])
            self._upgrade_subscribe_id_set = {
                str(value) for value in self._upgrade_subscribe_ids
            }
            raw_mode = str(get_val("upgrade_mode", "largest") or "largest").strip().lower()
            self._upgrade_mode = (
                raw_mode if raw_mode in {"coexist", "replace", "largest", "smallest"} else "largest"
            )
            self._episode_dedup_enabled = bool(get_val("episode_dedup_enabled", True))
            self._media_exists_guard_enabled = bool(
                get_val("media_exists_guard_enabled", True)
            )
            self._verify_landed_enabled = bool(get_val("verify_landed_enabled", True))
            self._prefer_template_named_version = bool(
                get_val("prefer_template_named_version", True)
            )
            self._quality_min_gain_percent = int(get_val("quality_min_gain_percent", 10) or 0)
            self._quality_min_gain_mb = int(get_val("quality_min_gain_mb", 200) or 0)
            # dev.18：本地资源目录未填时运行时自愈为默认 /strm，不改存量配置。
            self._local_resource_path = resolve_local_resource_path(
                get_val("local_resource_path", "")
            )
            # 媒体库一级目录：在网盘媒体库目录/本地媒体根路径下先建 电影/剧集 目录，再放二级分类
            self._type_folder_enabled = bool(get_val("type_folder_enabled", False))
            self._type_folder_movie = (
                    str(get_val("type_folder_movie", "电影") or "").strip().strip("/") or "电影"
            )
            self._type_folder_tv = (
                    str(get_val("type_folder_tv", "剧集") or "").strip().strip("/") or "剧集"
            )

    def _init_cloud_paths(self, cloud_transfer_path, cloud_media_root, cloud_transfer_paths, cloud_media_paths):
            """Phase 5 第 3 项（v1.20.0）：网盘路径：各盘转存/媒体库路径映射、当前盘路径与默认值回填。原 __init__ 第 396-434 行原样搬移，行为不变。"""
            paths = cloud_transfer_paths if cloud_transfer_paths is not None else self.transfer_ops._configured_transfer_paths(self._plugin)
            self._cloud_transfer_paths = {
                str(key).strip().lower(): self._normalize_cloud_path(value)
                for key, value in dict(paths or {}).items()
                if str(key).strip()
            }

            media_paths = cloud_media_paths if cloud_media_paths is not None else self.transfer_ops._configured_media_paths(self._plugin)
            self._cloud_media_paths = {
                str(key).strip().lower(): self._normalize_cloud_path(value)
                for key, value in dict(media_paths or {}).items()
                if str(key).strip()
            }

            # 优先从各网盘专属路径映射中取当前网盘路径，兼容显式参数传入
            drive_key = getattr(self._cloud_drive, "key", "") if self._cloud_drive else ""
            raw_transfer_path = (
                    cloud_transfer_path
                    or (self._cloud_transfer_paths.get(drive_key) if drive_key else None)
                    or "/"
            )
            self._cloud_transfer_path = (
                    str(raw_transfer_path or "/").strip().rstrip("/") or "/"
            )
            raw_media_root = (
                    cloud_media_root
                    or (self._cloud_media_paths.get(drive_key) if drive_key else None)
                    or "/"
            )
            self._CLOUD_MEDIA_ROOT = self._normalize_cloud_path(raw_media_root)

            if self._cloud_drive:
                self._cloud_transfer_paths.setdefault(
                    self._cloud_drive.key, self._cloud_transfer_path
                )
                self._cloud_media_paths.setdefault(
                    self._cloud_drive.key, self._CLOUD_MEDIA_ROOT
                )

    def _init_strm_media_server(self, get_val):
            from ...core.scraper import MediaScraper
            from ...utils import StrmGenerator, StrmTemplateError
            from ...utils.strm import resolve_strm_base_url
            from .media_server import MediaServerNotifier, MediaServerResolver
            """Phase 5 第 3 项（v1.20.0）：STRM 与媒体服务器：STRM 生成器、媒体服务器通知器与解析器。原 __init__ 第 435-518 行原样搬移，行为不变。"""
            self._strm_generate_enabled = bool(get_val("strm_generate_enabled", True))
            self._video_extensions = list(get_val("video_extensions", [".mkv", ".mp4", ".avi", ".iso"]))
            self._nfo_scrape_enabled = bool(get_val("nfo_scrape_enabled", False))
            self._image_scrape_enabled = bool(get_val("image_scrape_enabled", False))
            self._metadata_scraper = (
                MediaScraper(
                    nfo_enabled=self._nfo_scrape_enabled,
                    image_enabled=self._image_scrape_enabled,
                )
                if self._nfo_scrape_enabled or self._image_scrape_enabled
                else None
            )
            if self._metadata_scraper:
                enabled_types = "、".join(
                    name for enabled, name in (
                        (self._nfo_scrape_enabled, "NFO"),
                        (self._image_scrape_enabled, "图片"),
                    ) if enabled
                )
                if self._local_resource_path:
                    logger.info(
                        f"元数据刮削已启用：{enabled_types}，"
                        f"本地资源目录={self._local_resource_path}"
                    )
                else:
                    logger.warning(
                        f"元数据刮削已启用：{enabled_types}，但未配置本地资源目录，"
                        "无法生成 NFO 或图片"
                    )
            self._path_mapper = StrmGenerator(
                StrmGenerator.DEFAULT_BASE_URL, StrmGenerator.DEFAULT_TEMPLATE
            )
            self._strm_generator = None
            if self._strm_generate_enabled:
                if not self._playback_reference:
                    logger.error(
                        "当前网盘不支持播放引用，已停止直接生成 STRM"
                    )
                    self._strm_generate_enabled = False
                else:
                    # dev.18：播放地址未填时运行时自愈为默认地址，不改存量配置；
                    # 下面的 `if not s_base_url` 关停分支保留作兜底（自愈后实际不会触发）。
                    s_base_url = resolve_strm_base_url(
                        get_val("strm_base_url", "")
                    )
                    s_template = str(
                        get_val("strm_url_template", StrmGenerator.DEFAULT_TEMPLATE) or ""
                    ).strip()
                    if not s_base_url:
                        logger.warning(
                            "已开启「转存后生成 STRM」，但未填写播放地址前缀（STRM base_url），"
                            "本次不生成 STRM；请到「STRM 与播放」填 http://<主机>:<端口>"
                        )
                        self._strm_generate_enabled = False
                    else:
                        try:
                            self._strm_generator = StrmGenerator(
                                s_base_url,
                                s_template,
                                provider_variables=self._playback_reference.template_variables,
                            )
                        except StrmTemplateError as error:
                            logger.error(f"STRM 生成配置无效，已停止直接生成：{error}")

            # dev.18：媒体服务器刷新默认开（与 settings / core/config 默认值一致）。
            media_server_refresh_enabled = bool(get_val("media_server_refresh_enabled", True))
            media_servers = get_val("media_servers", None)
            media_server_path_mappings = get_val("media_server_path_mappings", "")
            media_server_refresh_delay = get_val("media_server_refresh_delay", 0)
            emby_mediainfo_enabled = bool(get_val("emby_mediainfo_enabled", False))

            self._media_server_path_mappings = str(media_server_path_mappings or "")
            self._media_server_notifier = MediaServerNotifier(
                enabled=media_server_refresh_enabled,
                mediaservers=media_servers,
                path_mappings=media_server_path_mappings,
                delay_seconds=media_server_refresh_delay,
                emby_mediainfo_enabled=emby_mediainfo_enabled,
            )
            self._notification_delay_seconds = max(
                0, int(media_server_refresh_delay or 0)
            )
            self._notification_batch_lock = threading.RLock()
            self._notification_batch: List[Dict[str, Any]] = []
            self._notification_batch_timer: Optional[threading.Timer] = None
            self._media_server_resolver = MediaServerResolver()
            MediaServerResolver.configure(media_servers)

    def _init_locks_caches(self):
            from ...utils.cache import create_platform_ttl_cache
            """Phase 5 第 3 项（v1.20.0）：锁与缓存：各并发锁与平台 TTL 缓存（识别/季目录/根目录/延期/基线等）。原 __init__ 第 519-570 行原样搬移，行为不变。"""
            self._offline_pending_lock = threading.RLock()
            self._pt_upgrade_lock = threading.RLock()
            self._pt_upgrade_active = set()
            self._platform_history_lock = threading.RLock()
            self._sync_metrics_lock = threading.RLock()
            self._sync_metrics: Dict[str, Dict[str, int]] = {}
            self._media_recognition_lock = threading.RLock()
            self._platform_media_recognition_lock = threading.Lock()
            self._media_recognition_cache = create_platform_ttl_cache(
                "sync:media_recognition", self,
                maxsize=self._MEDIA_RECOGNITION_CACHE_LIMIT,
                ttl=self._RUNTIME_CACHE_TTL,
            )
            self._media_recognition_inflight: Dict[Tuple[Any, ...], Future] = {}
            self._resource_season_dir_lock = threading.RLock()
            self._resource_season_dir_cache = create_platform_ttl_cache(
                "sync:resource_season_dirs", self,
                maxsize=self._RESOURCE_SEASON_DIR_CACHE_LIMIT,
                ttl=self._RUNTIME_CACHE_TTL,
            )
            self._platform_root_lock = threading.RLock()
            self._platform_root_cache = create_platform_ttl_cache(
                "sync:platform_roots", self,
                maxsize=self._PLATFORM_ROOT_CACHE_LIMIT,
                ttl=self._RUNTIME_CACHE_TTL,
            )
            self._subscribe_defer_lock = threading.RLock()
            self._subscribe_defer_cache = create_platform_ttl_cache(
                "sync:subscribe_defer", self,
                maxsize=self._SUBSCRIBE_DEFER_CACHE_LIMIT,
                ttl=self._SUBSCRIBE_DEFER_CACHE_TTL,
            )
            self._subscribe_calendar_cache = create_platform_ttl_cache(
                "sync:subscribe_calendar", self,
                maxsize=self._SUBSCRIBE_CALENDAR_CACHE_LIMIT,
                ttl=self._SUBSCRIBE_CALENDAR_CACHE_TTL,
            )
            self._baseline_cache_lock = threading.RLock()
            self._baseline_transfer_cache = create_platform_ttl_cache(
                "sync:baseline_transfer", self, maxsize=256,
                ttl=self._RUNTIME_CACHE_TTL,
            )
            self._baseline_media_server_cache = create_platform_ttl_cache(
                "sync:baseline_media_server", self, maxsize=256,
                ttl=self._RUNTIME_CACHE_TTL,
            )
            # 目标季目录列目录结果：判重与「历史记录存在性校验」共用（1.6.51）
            self._season_listing_cache = create_platform_ttl_cache(
                "sync:season_listing", self, maxsize=256,
                ttl=self._RUNTIME_CACHE_TTL,
            )
