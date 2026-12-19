"""插件配置应用：搜索渠道与 TG 监控。

P3 第一步：从 ``CloudSubscribeX`` 入口抽出两个最长的配置应用方法，
行为不变；入口类继承本 mixin，外部仍可调 ``plugin._apply_*``。
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from app.core.config import settings
from app.log import logger

from ..downloader.aria2 import configure_aria2, resolve_data_dir
from ..core.config import CONCURRENCY_AND_COOLDOWN_PARAMS
from .settings import PluginSettings

logger = logger or logging.getLogger(__name__)


import copy
import datetime
from threading import Event as ThreadEvent, RLock, local
from concurrent.futures import ThreadPoolExecutor

import pytz

from ..core.config import is_plugin_config_key
from ..domain.config_normalize import (
    clamp_organize_schedule_interval_hours,
    normalize_plugin_config,
)
from ..domain.media_scope import configure_media_path_ignores
from ..notify.templates import DEFAULT_TEMPLATES

class ConfigApplyMixin:
    def _sync_plugin_event_handler_state(self) -> None:
        """将成功应用后的启用状态同步到 MP 事件注册表。"""
        from app.core.event import eventmanager

        if self.get_state():
            eventmanager.enable_event_handler(type(self))
        else:
            eventmanager.disable_event_handler(type(self))

    def _apply_search_config(self, settings: PluginSettings) -> None:
        # 延迟导入：这些模块会拉起 MoviePilot 宿主依赖，入口加载期不能碰。
        from ..core.services.upload_quota import UploadQuota, clamp_limit_gb
        from ..search_core.scanner import SearchSourceRegistry
        from ..search_core.types import ensure_magnet_for_cloud_policy
        from ..utils.http_client import build_proxy_url, validate_proxy_address
        from ..utils.magnet import configure_magnet_metadata_url

        # 搜索渠道的启用与优先级只读渠道库（channels.json），配置项
        # search_source_order 只保留为迁移来源，不再进入运行态。
        self._search_source_order = self.get_enabled_search_sources()
        if not self._search_source_order:
            registered_sources = {d.id for d in SearchSourceRegistry.get_definitions()}
            raw_order = settings.search_source_order or []
            if isinstance(raw_order, str):
                raw_order = raw_order.split(",")
            self._search_source_order = list(dict.fromkeys(
                str(value).strip().lower()
                for value in raw_order
                if str(value).strip().lower() in registered_sources
            ))
            if self._search_source_order:
                logger.warning(
                    "渠道库为空，已回退到旧配置 search_source_order"
                )
        if self._search_source_order:
            logger.info(f"搜索资源优先级：{' > '.join(self._search_source_order)}")

        raw_search_proxy = str(settings.search_proxy or "").strip()
        self._search_proxy_username = str(settings.search_proxy_username or "").strip()
        self._search_proxy_password = str(settings.search_proxy_password or "")
        try:
            self._search_proxy_address = validate_proxy_address(raw_search_proxy)
            self._search_proxy = build_proxy_url(
                self._search_proxy_address,
                self._search_proxy_username,
                self._search_proxy_password,
            )
        except ValueError as error:
            logger.error(f"搜索渠道代理配置无效，本次使用直连：{error}")
            self._search_proxy_address = raw_search_proxy
            self._search_proxy = ""

        # 真实上传 115 的代理（只作用于 115 上传/API，源盘下载保持直连）
        raw_upload_proxy = str(
            settings.cross_transfer_upload_proxy or ""
        ).strip()
        # 插件没填时回落到 MP 自己的「网络设置」（PROXY_HOST），一处配置全站可用
        if not raw_upload_proxy:
            raw_upload_proxy = str(getattr(settings, "PROXY_HOST", "") or "").strip()
        upload_proxy_user = str(
            settings.cross_transfer_upload_proxy_username or ""
        ).strip()
        upload_proxy_pwd = str(
            settings.cross_transfer_upload_proxy_password or ""
        )
        try:
            upload_proxy_addr = validate_proxy_address(raw_upload_proxy)
            self._cross_transfer_upload_proxy = build_proxy_url(
                upload_proxy_addr, upload_proxy_user, upload_proxy_pwd,
            )
            # 3.7.8：同时存拆分形态给新驱动（dict 形式，见 _init_driver_p115）。
            self._cross_transfer_upload_proxy_server = upload_proxy_addr
            self._cross_transfer_upload_proxy_username = upload_proxy_user
            self._cross_transfer_upload_proxy_password = upload_proxy_pwd
        except ValueError as error:
            logger.warning(f"115 上传代理配置无效，本次使用直连：{error}")
            self._cross_transfer_upload_proxy = ""
            self._cross_transfer_upload_proxy_server = ""
            self._cross_transfer_upload_proxy_username = ""
            self._cross_transfer_upload_proxy_password = ""
        self._cross_transfer_daily_upload_limit_gb = clamp_limit_gb(
            settings.cross_transfer_daily_upload_limit_gb
        )
        self._upload_quota = UploadQuota(
            self, self._cross_transfer_daily_upload_limit_gb
        )

        # 3.9.1：顺序是“搜索顺序”（复刻原型 12 行），不是驱动清单——
        # 百度/UC/迅雷没有对应驱动，但搜索源（如片库）能返回这类结果；
        # 因此只按原型 12 项过滤，不再按驱动 id 过滤（旧逻辑会把百度/UC/
        # 迅雷连同用户已保存的顺序一起丢掉）。12 项字面量与 search/types.py
        # 的 RESOURCE_TYPE_ORDER 同值；这里不用 import 常量——测试脚手架
        # plugin_env 会把 cloudsubscribex 占位包绑到源码目录，跨包
        # import v3 新常量会在壳加载时 ImportError。
        # 驱动能力收窄另有 _cloud_drive_resource_types（drive_manager 回写），
        # 订阅搜索的 PanSou 等渠道仍按它判断结果能不能落盘。
        configured_resource_order = settings.resource_type_order
        if not isinstance(configured_resource_order, list):
            configured_resource_order = [configured_resource_order]
        self._resource_type_order = list(dict.fromkeys(
            str(item).strip().lower()
            for item in configured_resource_order
            if str(item).strip().lower() in {
                "115", "123", "quark", "alipan", "baidu", "uc", "tianyi",
                "yun139", "guangya", "xunlei", "magnet", "ed2k",
            }
        ))
        # 注意：_platform_download_policy 在 _apply_sync_config 里才落到
        # self 上（后于本函数），这里必须从 settings 读，不能读 self。
        download_policy = str(settings.platform_download_policy or "block")
        self._resource_type_order, magnet_added = ensure_magnet_for_cloud_policy(
            self._resource_type_order, download_policy,
        )
        if magnet_added:
            logger.warning(
                "平台下载策略为 cloud，已自动把 Magnet 加入资源类型顺序"
                "（Magnet 走 115 离线下载接管）"
            )
        configured_metadata_url = str(settings.magnet_metadata_url_template or "").strip()
        self._magnet_metadata_url_template = configure_magnet_metadata_url(configured_metadata_url)
        if self._magnet_metadata_url_template != configured_metadata_url:
            logger.warning("Magnet元数据地址模板无效，已恢复默认iTorrents地址")

        self._search_cache_enabled = bool(settings.search_cache_enabled)
        self._search_cache_ttl_minutes = max(1, min(int(settings.search_cache_ttl_minutes or 30), 1440))
        self._search_concurrency = max(1, min(int(settings.search_concurrency or 2), 5))
        self._search_source_timeout = max(5, min(int(settings.search_source_timeout or 60), 120))
        self._search_circuit_breaker_enabled = bool(settings.search_circuit_breaker_enabled)
        self._search_circuit_breaker_threshold = max(1, min(int(settings.search_circuit_breaker_threshold or 3),
                                                            10))
        self._search_circuit_breaker_cooldown = max(10,
                                                    min(int(settings.search_circuit_breaker_cooldown or 60),
                                                        600))

    def _apply_tg_monitor_config(self, settings: PluginSettings) -> None:
        """应用 TG 频道监控配置并启动/停止扫描线程。"""
        self._tg_monitor_enabled = bool(settings.tg_monitor_enabled)
        try:
            self._tg_api_id = int(settings.tg_api_id or 0)
        except (TypeError, ValueError):
            self._tg_api_id = 0
        self._tg_api_hash = str(settings.tg_api_hash or "").strip()
        self._tg_session = str(settings.tg_session or "").strip()
        self._tg_channels = self._split_multiline(settings.tg_channels)
        raw_channel_rules = settings.tg_channel_rules
        if isinstance(raw_channel_rules, str):
            self._tg_channel_rules = [raw_channel_rules] if raw_channel_rules.strip() else []
        elif isinstance(raw_channel_rules, (list, tuple)):
            self._tg_channel_rules = list(raw_channel_rules)
        else:
            self._tg_channel_rules = []
        self._tg_monitor_keywords = self._split_multiline(
            settings.tg_monitor_keywords
        )
        self._tg_monitor_exclude_keywords = self._split_multiline(
            settings.tg_monitor_exclude_keywords
        )
        try:
            scan_limit = int(settings.tg_monitor_scan_limit or 20)
        except (TypeError, ValueError):
            scan_limit = 20
        self._tg_monitor_scan_limit = max(1, min(scan_limit, 200))
        # 1.6.64 前的「全局频道 + 全局关键词」：一次性展开成逐频道规则并写回配置，
        # 之后只保留 tg_channel_rules 一个来源（旧键读一次即清空，避免两套配置互相覆盖）。
        if not self._tg_channel_rules and self._tg_channels:
            from ..tg.monitor import migrate_legacy_channel_rules
            migrated_rules = migrate_legacy_channel_rules(
                [],
                channels=self._tg_channels,
                keywords=self._tg_monitor_keywords,
                exclude_keywords=self._tg_monitor_exclude_keywords,
                scan_limit=self._tg_monitor_scan_limit,
            )
            self._tg_channel_rules = migrated_rules
            logger.info(
                f"TG 频道规则为空，已把旧版全局配置迁移为逐频道规则："
                f"{len(migrated_rules)} 个频道；旧键 tg_channels / "
                "tg_monitor_keywords / tg_monitor_exclude_keywords 已清空"
            )
            self._tg_channels = []
            self._tg_monitor_keywords = []
            self._tg_monitor_exclude_keywords = []
            self._persist_config_values(
                tg_channel_rules=migrated_rules,
                tg_channels="",
                tg_monitor_keywords="",
                tg_monitor_exclude_keywords="",
            )
        try:
            interval = int(settings.tg_monitor_interval_minutes or 10)
        except (TypeError, ValueError):
            interval = 10
        self._tg_monitor_interval_minutes = max(1, min(interval, 1440))
        try:
            max_items = int(settings.tg_monitor_max_items or 500)
        except (TypeError, ValueError):
            max_items = 500
        self._tg_monitor_max_items = max(50, min(max_items, 5000))
        # 白名单模式下与本频道关注订阅无关的消息是否仍入池。
        # 默认 False：只保留最近 50 条供回补匹配，其余不进池，避免占满配额。
        quality_preferences = {
            "enabled": settings.tg_quality_preference_enabled,
            "resolution_order": settings.tg_quality_resolution_order,
            "hdr_order": settings.tg_quality_hdr_order,
            "codec_order": settings.tg_quality_codec_order,
            "preferred_groups": settings.tg_quality_preferred_groups,
        }
        if self._tg_monitor_enabled and not (
                self._tg_api_id and self._tg_api_hash and self._tg_session):
            self._tg_monitor_enabled = False
            if settings.tg_monitor_enabled:
                logger.info(
                    "TG 频道监控已关闭：缺少 api_id / api_hash / 会话，"
                    "请在插件设置里先登录"
                )
        # 渠道库是 TG 规则的唯一运行来源：上面仍保留读配置（含旧全局配置的
        # 一次性迁移），只是作为迁移来源；运行态一律以渠道库为准。
        self._tg_channel_rules = self._tg_channel_rules_from_store()
        try:
            from ..tg.monitor import get_channel_monitor
            monitor = get_channel_monitor(self)
            monitor.configure(
                enabled=self._tg_monitor_enabled,
                api_id=self._tg_api_id,
                api_hash=self._tg_api_hash,
                session=self._tg_session,
                channels=self._tg_channels,
                channel_rules=self._tg_channel_rules,
                keywords=self._tg_monitor_keywords,
                exclude_keywords=self._tg_monitor_exclude_keywords,
                scan_limit=self._tg_monitor_scan_limit,
                interval_minutes=self._tg_monitor_interval_minutes,
                max_items=self._tg_monitor_max_items,
                quality_preferences=quality_preferences,
                auto_transfer_handler=self._auto_transfer_tg_item,
                auto_transfer_batch_handler=self._auto_transfer_tg_batch,
                subscribe_provider=self._tg_subscribe_rows,
            )
        except Exception as error:  # noqa: BLE001 - 监控不可用不应拖垮插件
            logger.warning(f"TG 频道监控初始化失败：{error}")

    def _apply_plugin_config(
                self, config: Optional[Dict[str, Any]], reset_runtime: bool = False
        ) -> None:
            """应用配置并重建相关服务；普通保存不重置同步任务状态。"""
            from ..core.hook import MessageRoutingHook
            from ..core.services import SkipStatsCollector
            from ..utils.file_parser import MediaFileParser
            config = dict(config or {})
            original_config = dict(config)
            # 上次应用失败可能已改写部分运行态，下一次必须完整重建。
            can_reuse_runtime = not getattr(self, "_config_apply_incomplete", False)
            self._config_apply_incomplete = True
            configure_media_path_ignores(config.get("media_server_ignore_paths", ""))
            config = normalize_plugin_config(config)
            if config != original_config:
                # 宿主仅在真正失败时返回 False，None 表示库中已是该配置（无需更新）。
                if self.update_config(config) is False:
                    logger.warning("订阅接管配置迁移持久化失败，本次运行仍使用迁移后配置")
                else:
                    logger.info("插件配置已清理并迁移到当前格式")
            # P4：配置收敛——这里解析一次，下面的 _apply_* 与热更新都读它。
            # 注意：模块顶层已有 MP 全局 settings，这里用 plugin_settings，避免撞名。
            plugin_settings = PluginSettings.from_config(config)
            self._settings = plugin_settings
            hot_keys = {
                "show_sidebar_nav",
                "agent_enabled",
                "direct_transfer_enabled",
                "title_subscribe_enabled",
                "subscribe_all_missing_seasons",
                "subscribe_skip_season_zero",
                "subscribe_season_limit",
                "notify",
                "notification_type",
                "webhook_enabled",
                "webhook_url",
                "webhook_method",
                "webhook_timeout",
                "media_server_refresh_enabled",
                "media_servers",
                "media_server_ignore_paths",
                "media_server_path_mappings",
                "media_server_refresh_delay",
                "emby_proxy_enabled",
                "emby_proxy_port",
                "emby_proxy_upstream",
                "emby_proxy_allowed_clients",
                "emby_mediainfo_enabled",
                "platform_media_sync_enabled",
                "platform_deep_delete_enabled",
                "platform_deep_delete_title_keywords",
                "video_extensions",
                "subtitle_extensions",
            }
            changed_keys = set()
            if not reset_runtime and self._applied_config and can_reuse_runtime:
                changed_keys = {
                    key for key in set(self._applied_config) | set(config)
                    if self._applied_config.get(key) != config.get(key)
                }
                if not changed_keys:
                    # v1.15.0：配置没变也重登一次下载器条目（幂等、条目已在
                    # 时不写）；2026-11-18 线上条目丢过一次，init_plugin 外
                    # 的热更新路径原来从不重登，运行中丢了无人恢复。
                    self._ensure_downloader_entry()
                    self._sync_plugin_event_handler_state()
                    self._config_apply_incomplete = False
                    return
                if changed_keys <= hot_keys:
                    self._show_sidebar_nav = bool(plugin_settings.show_sidebar_nav)
                    self._agent_enabled = bool(plugin_settings.agent_enabled)
                    self._direct_transfer_enabled = bool(
                        plugin_settings.direct_transfer_enabled
                    )
                    self._title_subscribe_enabled = bool(
                        plugin_settings.title_subscribe_enabled
                    )
                    self._subscribe_all_missing_seasons = bool(plugin_settings.subscribe_all_missing_seasons)
                    self._subscribe_skip_season_zero = bool(plugin_settings.subscribe_skip_season_zero)
                    try:
                        self._subscribe_season_limit = max(0, int(plugin_settings.subscribe_season_limit))
                    except (TypeError, ValueError):
                        self._subscribe_season_limit = 0
                    if "video_extensions" in changed_keys or "subtitle_extensions" in changed_keys:
                        video_exts, sub_exts = MediaFileParser.configure_extensions(
                            video_extensions=plugin_settings.video_extensions,
                            subtitle_extensions=plugin_settings.subtitle_extensions,
                        )
                        self._video_extensions = sorted(video_exts)
                        self._subtitle_extensions = sorted(sub_exts)
                    self._apply_notification_config(plugin_settings)
                    self._get_component(MessageRoutingHook).install()
                    self._applied_config = copy.deepcopy(config)
                    from app.core.plugin import PluginManager
                    PluginManager().clear_plugin_agent_tools_cache()
                    logger.info("基础开关或扩展名/通知配置已热更新，网盘与搜索客户端保持运行")
                    # v1.15.0：热更新出口也重登下载器条目（同上）。
                    self._ensure_downloader_entry()
                    self._sync_plugin_event_handler_state()
                    self._config_apply_incomplete = False
                    return
            self.stop_service(preserve_subscribe_queue=not reset_runtime)
            self._stop_event = ThreadEvent()
            if reset_runtime:
                self._sync_running = False
                self._sync_status = "idle"
                self._sync_task_text = "当前没有订阅处理任务"
                self._sync_progress = 0
                self._sync_context = {}
                self._skip_stats = SkipStatsCollector()
                self._sync_run_started_at = 0
                self._sync_last_finished_at = 0
                self._sync_last_elapsed_ms = 0
                self._sync_tasks_lock = RLock()
                self._task_local = local()
                self._sync_tasks = {}
                with self._runtime_revision_lock:
                    self._runtime_revision = 0
                    self._history_revision = 0
                with self._pending_config_lock:
                    self._pending_config = None
                self._subscribe_search_queue_lock = RLock()
                self._subscribe_search_pending = {}
                self._subscribe_search_active = {}
                self._subscribe_search_recent = {}
                self._subscribe_search_queue_shutdown = ThreadEvent()
                self._subscribe_search_coordinator_running = False
                self._subscribe_search_queue_revision = 0
                self._sync_operation_executor = ThreadPoolExecutor(
                    max_workers=1,
                    thread_name_prefix="cloudsubscribe-sync-operation",
                )
                self._subscribe_search_originals = {}
                self._subscribe_chain_originals = {}
                self._platform_search_originals = {}
                self._interaction_originals = {}
            else:
                if self._sync_tasks_lock is None:
                    self._sync_tasks_lock = RLock()
                if self._task_local is None:
                    self._task_local = local()
                if self._sync_operation_executor is None:
                    self._sync_operation_executor = ThreadPoolExecutor(
                        max_workers=1,
                        thread_name_prefix="cloudsubscribe-sync-operation",
                    )

            if config:
                for key, val in config.items():
                    # 1.12.20 Phase 1：只允许白名单配置键落到实例属性上；
                    # 白名单外的新键直接忽略并记 warning，绝不抛错。
                    if not is_plugin_config_key(key):
                        logger.warning(f"忽略未知插件配置键：{key}（未进白名单）")
                        continue
                    setattr(self, f"_{key}", val)

                # 渠道库是搜索源与 TG 频道的唯一运行来源：先迁移旧配置，
                # 再让 _apply_search_config / _apply_tg_monitor_config 读渠道库。
                self._migrate_channels_from_config(config)
                self._apply_base_config(plugin_settings)
                self._apply_notification_config(plugin_settings)
                self._cloud_drive_key = str(plugin_settings.cloud_drive or "115").strip().lower()
                self._apply_search_config(plugin_settings)
                self._apply_sync_config(plugin_settings)

            # 初始化客户端/handlers
            self._init_clients()
            self._init_handlers()
            # 阶段 C：STRM / 整理服务（每次应用配置时重建，与驱动/转移同款）；
            # organize 依赖 strm，strm 先建；建好后把整理触发绑到转移服务上。
            self._init_strm_service()
            self._init_strm2_service()
            self._init_organize_service()
            self._bind_organize_trigger()
            if self._sync_handler:
                # 1.12.14/1.12.15：清理插件以前写进 MP 整理历史的镜像记录
                # （PanSou → 115网盘、复制等），幂等、每次启动都跑。
                # v1.28.1 例外（用户 2026-11-20 定方向 A）：直出 strm 时插件
                # 经 MP 官方外部登记映射补写一行（origin="external"、
                # downloader 为空、src 为真实 115 路径），清理的两个条件都
                # 匹配不到补写行，补写行不受影响。
                self._sync_handler.remove_platform_transfer_history_mirror()
                # v1.29.6：修复 v1.28.1 补写坏掉的 registration（缺 actor_id、
                # 多 note），否则 #/history 整页查不到（model_validate 抛错）。
                # 幂等、只动插件补写行、失败不挡启动。
                try:
                    self._sync_handler.repair_backfill_registrations()
                except Exception as error:  # noqa: BLE001 - 修复失败不得影响插件主流程
                    logger.warning(f"修复补写 registration 失败（不影响启动）：{error}")
            self._update_offline_monitor(
                self._sync_handler.count_offline_monitor_pending(
                    self._sync_handler.get_pending_finalize_tasks()
                )
                if self._sync_handler else 0
            )
            service_config_keys = {
                "enabled", "cron", "auto_subscribe_enabled", "auto_subscribe_cron",
                "auto_subscribe_douban_enabled", "auto_subscribe_maoyan_enabled",
                "auto_subscribe_netflix_enabled", "auto_subscribe_mikan_enabled",
                "auto_subscribe_tmdb_enabled", "auto_subscribe_bangumi_enabled", "auto_subscribe_anilist_enabled",
                "checkin_cron", "checkin_auto_retry", "checkin_retry_count",
                "takeover_new_subscribes",
                "block_start_time", "block_end_time", "block_system_subscribe",
                "platform_download_policy", "block_platform_downloads",
                "takeover_platform_downloads",
                # v1.27.0：交给 MP 调度的插件维护任务
                "strm_generate_enabled", "strm_full_scan_enabled",
                "strm_increment_enabled", "strm_increment_minutes",
                # #46 strm：分享 STRM 定时同步/失效清理开关与 cron 变化时刷新维护任务。
                "share_strm_sync_enabled", "share_strm_sync_cron",
                "share_strm_cleanup_enabled", "share_strm_cleanup_cron",
                "organize_schedule_enabled", "organize_schedule_interval_hours",
                "organize_enabled", "organize_source_path", "organize_schedule_auto_execute",
            }
            try:
                from ..checkin.registry import get_checkin_definitions
                for defn in get_checkin_definitions().values():
                    service_config_keys.add(f"{defn.key}_checkin_enabled")
                    service_config_keys.add(f"{defn.key}_checkin_mode")
                    if getattr(defn, "credential_keys", None):
                        service_config_keys.update(defn.credential_keys)
            except Exception as error:
                logger.debug(f"动态收集服务签到配置键异常: {error}", exc_info=True)
            # 失败恢复必须重建宿主任务；晚期失败时 _applied_config 可能已更新。
            if reset_runtime or not can_reuse_runtime or changed_keys & service_config_keys:
                self._refresh_platform_services()
            self._install_subscribe_search_takeover()
            self._get_component(MessageRoutingHook).install()

            action = "插件初始化" if reset_runtime else "插件配置已应用"
            self._applied_config = copy.deepcopy(config)
            from app.core.plugin import PluginManager
            PluginManager().clear_plugin_agent_tools_cache()
            logger.info(
                f"{action}：代码版本={self.plugin_version}, "
                f"接管时段={self._block_start_time}~{self._block_end_time}, "
                f"平台下载策略={self._platform_download_policy}, "
                f"网盘洗版={'开启' if self._enable_cloud_upgrade else '关闭'}, "
                f"洗版模式={self._upgrade_mode}, "
                f"洗版范围={'指定订阅' if self._upgrade_subscribe_ids else '全部'}, "
                f"当前接管态={self._is_takeover_active()}")
            self._start_residue_cleanup()
            # v1.27.0：STRM 全量/增量、115 整理定时、重试索引维护四个固定周期任务
            # 改由 MP 调度（get_service → _run_scheduled_task），不再挂插件自建调度器；
            # 开关/周期变化通过上面的 _refresh_platform_services 让 MP 重建服务。
            # 配置保存可能改了开关/端口：apply 末尾同步一次代理运行态
            # （stop_service 在重载开头已经停过，这里按新配置重新决定起不起）。
            try:
                from ..emby.proxy import start_emby_proxy

                start_emby_proxy(self)
            except Exception as error:  # noqa: BLE001 - 反代失败不得影响插件主流程
                logger.error(f"Emby 302 反代同步启停失败：{error}")

            # 调度一次性任务。
            if self._auto_subscribe_onlyonce:
                logger.info("榜单自动订阅服务启动，立即运行一次")
                self._scheduler_registry().ensure_job(
                    "cloudsubscribe_auto_subscribe_once",
                    func=self._run_auto_subscribe_once,
                    trigger="date",
                    run_date=(
                        datetime.datetime.now(tz=pytz.timezone(settings.TZ))
                        + datetime.timedelta(seconds=3)
                    ),
                )
                self._auto_subscribe_onlyonce = False
                self._persist_config_values(auto_subscribe_onlyonce=False)

            # v1.15.0：配置应用完成重登下载器条目（同上）。
            self._ensure_downloader_entry()
            self._sync_plugin_event_handler_state()
            self._config_apply_incomplete = False

    def _apply_sync_config(self, settings: PluginSettings) -> None:
            from ..utils.file_matcher import FileMatcher
            from ..utils.file_parser import MediaFileParser
            from ..utils.strm import (
                resolve_local_resource_path,
                resolve_strm_base_url,
            )
            self._transfer_task_batch_size = int(settings.transfer_task_batch_size or 50)
            self._cross_transfer_enabled = bool(settings.cross_transfer_enabled)
            # 3.9.1：下载转存页“下载与直存”组两开关（复刻原型形态补回）。
            # 只存值、不分支、不改行为：路由由 Howard 2026-12-03 11:14 架构定死——
            # 非 115 源一律下载到本地 /downloads/ 走 MP 整理链，115 分享一律直存
            # 转存目录；开关关掉后的行为待 Howard 定，本轮键只存值、管线不读它们。
            self._download_non115_to_local = bool(settings.download_non115_to_local)
            self._share_direct_to_staging = bool(settings.share_direct_to_staging)
            raw_cross_types = settings.cross_transfer_media_types
            if isinstance(raw_cross_types, str):
                raw_cross_types = [value.strip().lower() for value in raw_cross_types.split(",")]
            self._cross_transfer_media_types = [
                                                   value for value in (raw_cross_types or []) if value in {"movie", "tv"}
                                               ] or ["movie", "tv"]
            self._cross_transfer_download_path = str(settings.cross_transfer_download_path or "").strip()
            self._cross_transfer_download_threads = max(1,
                                                        min(int(settings.cross_transfer_download_threads or 16), 256))
            self._cross_transfer_max_concurrent = max(1, min(int(settings.cross_transfer_max_concurrent or 2), 10))
            self._cross_transfer_aria2_enabled = bool(
                settings.cross_transfer_aria2_enabled
            )
            self._cross_transfer_aria2_connections = max(
                1,
                min(int(settings.cross_transfer_aria2_connections or 64), 96),
            )
            self._cross_transfer_aria2_max_concurrent = max(
                1,
                min(int(settings.cross_transfer_aria2_max_concurrent or 2), 4),
            )
            self._cross_transfer_aria2_min_split_size = str(
                settings.cross_transfer_aria2_min_split_size or "1M"
            ).strip() or "1M"
            self._cross_transfer_aria2_disk_cache = str(
                settings.cross_transfer_aria2_disk_cache or "32M"
            ).strip() or "32M"
            try:
                configure_aria2(
                    enabled=self._cross_transfer_aria2_enabled,
                    connections=self._cross_transfer_aria2_connections,
                    max_concurrent=self._cross_transfer_aria2_max_concurrent,
                    min_split_size=self._cross_transfer_aria2_min_split_size,
                    disk_cache=self._cross_transfer_aria2_disk_cache,
                    data_dir=resolve_data_dir(
                        self._cross_transfer_download_path, self.get_data_path()
                    ),
                )
            except Exception as error:  # noqa: BLE001 - 配置失败不得阻塞插件加载
                logger.warning(f"配置 aria2 下载引擎失败：{error}")
            # Gopeed 下载引擎（第 3 步）：开关默认关（opt-in），只存值；
            # 装配点 service_init 按开关决定夸克下载器挂内置还是 Gopeed。
            self._gopeed_enabled = bool(settings.gopeed_enabled)
            self._gopeed_url = str(settings.gopeed_url or "").strip()
            self._gopeed_token = str(settings.gopeed_token or "").strip()
            try:
                gopeed_connections = int(settings.gopeed_connections or 0)
            except (TypeError, ValueError):
                gopeed_connections = 0
            # 0 = 不显式传连接数，沿用 Gopeed 服务端全局（实测 256）。
            self._gopeed_connections = max(0, min(gopeed_connections, 256))
            self._gopeed_residue_cleanup = bool(settings.gopeed_residue_cleanup)
            try:
                gopeed_max_concurrent = int(
                    settings.gopeed_max_concurrent_tasks or 5
                )
            except (TypeError, ValueError):
                gopeed_max_concurrent = 5
            self._gopeed_max_concurrent_tasks = max(
                1, min(gopeed_max_concurrent, 10)
            )
            # gopeed_download_path 是 Gopeed 容器内下载目录：空 = 不做路径翻译
            #（向后兼容），不要回落成 MP 侧路径，否则翻译被悄悄关掉。
            self._gopeed_download_path = str(
                settings.gopeed_download_path or ""
            ).strip()
            self._cross_transfer_direct_stream = bool(settings.cross_transfer_direct_stream)
            try:
                upload_concurrency = int(
                    settings.cross_transfer_upload_concurrency
                )
            except (TypeError, ValueError):
                upload_concurrency = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_concurrency"]["default"]
            # 0 表示关闭 115 分片并发上传（回退顺序上传），上限 16。
            self._cross_transfer_upload_concurrency = max(0, min(upload_concurrency, 16))
            self._sync_cross_transfer_upload_concurrency()
            # 115 上传分片大小（MB）：驱动 partsize_mb，非法值回落表默认值。
            try:
                partsize_mb = int(
                    settings.cross_transfer_upload_partsize_mb
                )
            except (TypeError, ValueError):
                partsize_mb = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_partsize_mb"]["default"]
            self._cross_transfer_upload_partsize_mb = max(5, min(partsize_mb, 512))
            # 115 上传熔断器配置（Phase 3b-10）：阈值/冷却，非法值回落表默认值。
            try:
                breaker_threshold = int(
                    settings.cross_transfer_upload_breaker_threshold
                )
            except (TypeError, ValueError):
                breaker_threshold = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_breaker_threshold"]["default"]
            self._cross_transfer_upload_breaker_threshold = max(1, min(breaker_threshold, 100))
            try:
                breaker_cooldown = float(
                    settings.cross_transfer_upload_breaker_cooldown_seconds
                )
            except (TypeError, ValueError):
                breaker_cooldown = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_breaker_cooldown_seconds"]["default"]
            self._cross_transfer_upload_breaker_cooldown_seconds = max(5.0, min(breaker_cooldown, 3600.0))
            self._sync_upload_breaker_config()

            # 3.2.0：上传引擎三档 + 上传后校验 + 断点续传（网盘页“上传引擎”组）。
            # 白名单循环已把原始值落到实例属性，这里只做归一化（非法值回落默认值）。
            upload_engine = str(settings.upload_engine or "auto").strip().lower()
            self._upload_engine = upload_engine if upload_engine in {"auto", "p115oss", "oss2"} else "auto"
            self._upload_verify_enabled = bool(settings.upload_verify_enabled)
            try:
                verify_retries = int(settings.upload_verify_retries)
            except (TypeError, ValueError):
                verify_retries = 2
            self._upload_verify_retries = max(1, min(verify_retries, 5))
            self._upload_resume_enabled = bool(settings.upload_resume_enabled)

            rapid_miss_action = str(
                settings.cross_transfer_rapid_miss_action or "abort"
            ).strip().lower()
            # 秒传未命中处理：fallback=回落普通上传（默认）；abort=中止且不真实上传。
            # 非法值一律回退 fallback，保证老行为逐字节不变。
            # 阶段 B 已废弃：新链路里秒传由驱动内部探针、失败不重试，
            # 该键只保留读取（不改设置页），不再同步给任何服务。
            self._cross_transfer_rapid_miss_action = (
                rapid_miss_action if rapid_miss_action in {"fallback", "abort"} else "fallback"
            )
            self._apply_tg_monitor_config(settings)
            self._residue_cleanup = bool(
                settings.cross_transfer_residue_cleanup
            )
            # 1.32.0：真名媒体残留保留期（小时），0 = 关闭；非法值回落 24。
            try:
                real_name_hours = int(
                    settings.cross_transfer_real_name_retention_hours
                )
            except (TypeError, ValueError):
                real_name_hours = 24
            self._cross_transfer_real_name_retention_hours = max(0, min(real_name_hours, 168))

            self._subscription_concurrency = max(1, min(int(settings.subscription_concurrency or 2), 5))
            self._batch_size = int(settings.batch_size or 20)
            self._batch_interval = max(0, min(float(settings.batch_interval or 0), 60))
            self._transfer_risk_cooldown = max(60, min(int(settings.transfer_risk_cooldown or 1800), 86400))
            self._skip_other_season_dirs = settings.skip_other_season_dirs
            # 跨季路径守卫：分享目录季号与目标季冲突时拒绝进候选（file_matcher 类级开关）
            self._cross_season_path_guard = bool(settings.cross_season_path_guard)
            FileMatcher.path_season_guard_enabled = self._cross_season_path_guard
            # 期集换算规则（综艺「第N期上/下」→ 集号），空配置保持原行为
            self._period_episode_rules_text = str(
                settings.period_episode_rules or ""
            )
            FileMatcher.period_episode_rules = self._parse_period_episode_rules(
                self._period_episode_rules_text
            )
            configured_video_exts, configured_sub_exts = MediaFileParser.configure_extensions(
                video_extensions=settings.video_extensions,
                subtitle_extensions=settings.subtitle_extensions,
            )
            self._video_extensions = sorted(configured_video_exts)
            self._subtitle_extensions = sorted(configured_sub_exts)

            self._upgrade_subscribe_ids = settings.upgrade_subscribe_ids or []
            self._self_heal_interval = int(settings.self_heal_interval)
            self._enable_cloud_upgrade = bool(settings.enable_cloud_upgrade)
            self._enable_pt_upgrade = bool(settings.enable_pt_upgrade)
            self._upgrade_mode = str(settings.upgrade_mode or "largest").strip().lower()
            if self._upgrade_mode not in {"coexist", "replace", "largest", "smallest"}:
                self._upgrade_mode = "largest"
            self._episode_dedup_enabled = bool(settings.episode_dedup_enabled)
            self._media_exists_guard_enabled = bool(
                settings.media_exists_guard_enabled
            )
            self._verify_landed_enabled = bool(settings.verify_landed_enabled)
            self._prefer_template_named_version = bool(
                settings.prefer_template_named_version
            )
            if self._upgrade_mode == "coexist" and self._episode_dedup_enabled:
                logger.warning(
                    "洗版模式为「新旧共存」：按季集判重不生效，"
                    "需要替换请改成「保留最大文件 / 保留最小文件 / 直接替换」"
                )
            self._quality_min_gain_percent = int(settings.quality_min_gain_percent or 0)
            self._upgrade_episode_limit = max(
                0, int(settings.upgrade_episode_limit or 0)
            )
            self._quality_min_gain_mb = int(settings.quality_min_gain_mb or 0)
            # dev.18：本地资源目录未填时运行时自愈为默认 /strm，
            # 不改存量配置本身；显式填了值时不记日志。
            self._local_resource_path = resolve_local_resource_path(
                settings.local_resource_path
            )
            if not str(settings.local_resource_path or "").strip():
                logger.info("本地资源目录未填写，使用默认 /strm")
            self._type_folder_enabled = bool(settings.type_folder_enabled)
            self._type_folder_movie = (
                    str(settings.type_folder_movie or "").strip().strip("/") or "电影"
            )
            self._type_folder_tv = (
                    str(settings.type_folder_tv or "").strip().strip("/") or "剧集"
            )

            # v1.30.0 阶段 4：organize_after_transfer 已退役（转存后整理恒开，
            # 旧值由 normalize 静默丢弃）；类默认值 True 保持行为不变。
            self._organize_subtitles = bool(settings.organize_subtitles)
            self._subtitle_traditional_to_simplified = bool(settings.subtitle_traditional_to_simplified)
            self._anime_pack_preferred = bool(settings.anime_pack_preferred)
            self._offline_timeout = max(10, min(int(settings.offline_timeout or 30), 1440))
            self._strm_generate_enabled = bool(settings.strm_generate_enabled)
            # dev.19：115STRM 式目录对（全量/增量各一组）与黑名单、remove_unless
            # 清理开关——字符串按行切、列表逐项 strip（前端 textarea 保存后
            # 可能是字符串；解析成对/关键词在 StrmService 里做）。
            def _lines(value: Any):
                if isinstance(value, str):
                    return [
                        line.strip()
                        for line in value.splitlines() if line.strip()
                    ]
                if isinstance(value, (list, tuple)):
                    return [
                        str(item or "").strip()
                        for item in value if str(item or "").strip()
                    ]
                return []

            self._strm_full_sync_paths = _lines(settings.strm_full_sync_paths)
            self._strm_increment_sync_paths = _lines(
                settings.strm_increment_sync_paths
            )
            self._strm_generate_blacklist = _lines(settings.strm_generate_blacklist)
            self._strm_full_sync_remove_unless_strm = bool(
                settings.strm_full_sync_remove_unless_strm
            )
            self._strm_full_sync_remove_unless_dir = bool(
                settings.strm_full_sync_remove_unless_dir
            )
            self._strm_full_sync_remove_unless_file = bool(
                settings.strm_full_sync_remove_unless_file
            )
            try:
                self._strm_full_sync_remove_unless_max_threshold = max(
                    0, int(settings.strm_full_sync_remove_unless_max_threshold or 0)
                )
            except (TypeError, ValueError):
                self._strm_full_sync_remove_unless_max_threshold = 10
            try:
                self._strm_full_sync_remove_unless_stable_threshold = max(
                    0, int(settings.strm_full_sync_remove_unless_stable_threshold or 0)
                )
            except (TypeError, ValueError):
                self._strm_full_sync_remove_unless_stable_threshold = 5
            self._strm_increment_sync_remove_unless_strm = bool(
                settings.strm_increment_sync_remove_unless_strm
            )
            self._strm_increment_sync_remove_unless_dir = bool(
                settings.strm_increment_sync_remove_unless_dir
            )
            self._strm_increment_sync_remove_unless_file = bool(
                settings.strm_increment_sync_remove_unless_file
            )
            try:
                self._strm_increment_sync_remove_unless_max_threshold = max(
                    0, int(settings.strm_increment_sync_remove_unless_max_threshold or 0)
                )
            except (TypeError, ValueError):
                self._strm_increment_sync_remove_unless_max_threshold = 10
            try:
                self._strm_increment_sync_remove_unless_stable_threshold = max(
                    0, int(settings.strm_increment_sync_remove_unless_stable_threshold or 0)
                )
            except (TypeError, ValueError):
                self._strm_increment_sync_remove_unless_stable_threshold = 5
            self._strm_full_scan_enabled = bool(settings.strm_full_scan_enabled)
            self._strm_full_scan_overwrite = bool(settings.strm_full_scan_overwrite)
            # 覆盖模式：smart=只重写内容不一致（默认）；always=无条件重写；
            # skip=只补缺失。旧布尔键 True 时迁移为 always 以保持旧行为。
            raw_mode = str(getattr(settings, "strm_full_scan_overwrite_mode", "") or "").strip().lower()
            if raw_mode not in ("skip", "smart", "always"):
                raw_mode = "always" if self._strm_full_scan_overwrite else "smart"
            self._strm_full_scan_overwrite_mode = raw_mode
            self._strm_increment_enabled = bool(settings.strm_increment_enabled)
            try:
                self._strm_increment_minutes = max(
                    1, min(int(settings.strm_increment_minutes or 10), 1440)
                )
            except (TypeError, ValueError):
                self._strm_increment_minutes = 10
            try:
                self._strm_increment_budget = max(
                    30, min(int(settings.strm_increment_budget or 180), 3600)
                )
            except (TypeError, ValueError):
                self._strm_increment_budget = 180
            # 阶段 C：全量预算做成配置键 strm_full_scan_budget（默认 900 秒，
            # 0=不限；此前是类属性，现由配置落库）。
            try:
                self._strm_full_scan_budget = max(
                    0, int(settings.strm_full_scan_budget or 0)
                )
            except (TypeError, ValueError):
                self._strm_full_scan_budget = 900
            # v1.30.0 阶段 4：organize_source_path 已退役（整理台源目录改
            # 为手动现选，旧值由 normalize 静默丢弃）；类默认值 "" 保持行为不变。
            try:
                organize_max_files = int(settings.organize_max_files or 500)
            except (TypeError, ValueError):
                organize_max_files = 500
            try:
                organize_max_depth = int(settings.organize_max_depth or 8)
            except (TypeError, ValueError):
                organize_max_depth = 8
            self._organize_max_files = max(1, min(organize_max_files, 5000))
            self._organize_max_depth = max(1, min(organize_max_depth, 20))
            self._organize_include_subtitles = bool(settings.organize_include_subtitles)
            self._organize_conflict_policy = str(settings.organize_conflict_policy or "skip")
            # 3.9.1：未识别隔离子目录名（配置键 organize_quarantine_dir，
            # 默认 "_未识别"，与 organize/plan.py 的 QUARANTINE_DIR 一致）；
            # 只取纯目录名（去首尾斜杠），空值回落默认，避免拼出非法路径。
            self._organize_quarantine_dir = (
                str(settings.organize_quarantine_dir or "_未识别")
                .strip().strip("/") or "_未识别"
            )
            # 3.9.6 P0-9：整理总开关加载（默认 True；core/config.py 默认值
            # 由另一组统一加，这里兜底 True，未保存过该键的老配置不受影响）。
            self._organize_enabled = bool(settings.organize_enabled)
            self._organize_schedule_enabled = bool(settings.organize_schedule_enabled)
            self._organize_schedule_cron = str(settings.organize_schedule_cron or "0 4 * * *")
            # 3.8.0：整理定时改间隔；cron 键仍读入（存量值保留），但不再参与调度。
            self._organize_schedule_interval_hours = clamp_organize_schedule_interval_hours(
                settings.organize_schedule_interval_hours
            )
            self._organize_schedule_auto_execute = bool(settings.organize_schedule_auto_execute)
            self._organize_schedule_notify = bool(settings.organize_schedule_notify)
            # 阶段 C：单次整理上限做成配置项（默认 500 组/1000 目录/每批 100，
            # 增量扫描与整理完生成 STRM 默认开；读配置即生效，经 config_getter 现读）。
            try:
                organize_max_groups = int(settings.organize_max_groups or 500)
            except (TypeError, ValueError):
                organize_max_groups = 500
            self._organize_max_groups = max(1, organize_max_groups)
            try:
                organize_max_dirs = int(settings.organize_max_dirs or 1000)
            except (TypeError, ValueError):
                organize_max_dirs = 1000
            self._organize_max_dirs = max(1, organize_max_dirs)
            try:
                organize_batch_size = int(settings.organize_batch_size or 100)
            except (TypeError, ValueError):
                organize_batch_size = 100
            self._organize_batch_size = max(1, organize_batch_size)
            self._organize_increment_enabled = bool(settings.organize_increment_enabled)
            self._organize_generate_strm = bool(settings.organize_generate_strm)
            self._nfo_scrape_enabled = bool(settings.nfo_scrape_enabled)
            self._image_scrape_enabled = bool(settings.image_scrape_enabled)
            # dev.18：播放地址未填时运行时自愈为默认地址，不改存量配置本身；
            # 显式填了值时不记日志。
            self._strm_base_url = resolve_strm_base_url(settings.strm_base_url)
            if not str(settings.strm_base_url or "").strip():
                logger.info(
                    "播放地址未填写，使用默认 http://moviepilot-v3:3000"
                )
            self._strm_url_template = str(settings.strm_url_template).strip()

            self._timeout_enabled = bool(settings.timeout_enabled)
            for key in (
                    "timeout_default_connect",
                    "timeout_default_pool",
                    "timeout_default_read",
                    "timeout_default_write",
                    "timeout_slow_connect",
                    "timeout_slow_pool",
                    "timeout_slow_read",
                    "timeout_slow_write",
            ):
                setattr(self, f"_{key}", max(0, float(getattr(settings, key) or 0)))

            # 缺省保旧值：同 cron，配置里没给时沿用当前值。
            self._block_start_time = str(
                settings.block_start_time
                if "block_start_time" in settings.present
                else self._block_start_time
            ) or self._block_start_time
            self._block_end_time = str(
                settings.block_end_time
                if "block_end_time" in settings.present
                else self._block_end_time
            ) or self._block_end_time
            self._block_system_subscribe = bool(settings.block_system_subscribe)
            self._takeover_new_subscribes = bool(settings.takeover_new_subscribes)
            self._platform_download_policy = str(settings.platform_download_policy or "block")

    def _apply_notification_config(self, settings: PluginSettings) -> None:
            # 延迟导入：notify/webhook 会拉起 app.utils.http 宿主依赖，入口加载期不能碰。
            from ..notify.webhook import WebhookHandler

            self._notify = bool(settings.notify)
            # 模板键只有 3 个，直接写死键名（不用 getattr 循环，便于架构测试锁死）。
            self._notify_templates = {
                "notify_template_upgrade": str(settings.notify_template_upgrade or "").strip()
                or DEFAULT_TEMPLATES["notify_template_upgrade"],
                "notify_template_checkin": str(settings.notify_template_checkin or "").strip()
                or DEFAULT_TEMPLATES["notify_template_checkin"],
                "notify_template_delete": str(settings.notify_template_delete or "").strip()
                or DEFAULT_TEMPLATES["notify_template_delete"],
            }
            self._notification_type = self._resolve_notification_type(
                settings.notification_type
            )
            self._webhook_enabled = bool(settings.webhook_enabled)
            self._webhook_url = str(settings.webhook_url or "").strip()
            self._webhook_method = str(settings.webhook_method or "POST").upper()
            if self._webhook_method not in {"POST", "GET"}:
                self._webhook_method = "POST"
            self._webhook_timeout = max(
                1, min(int(settings.webhook_timeout or 10), 120)
            )
            self._media_server_refresh_enabled = bool(
                settings.media_server_refresh_enabled
            )
            self._media_servers = list(settings.media_servers or [])
            self._media_server_ignore_paths = str(
                settings.media_server_ignore_paths or ""
            ).strip()
            configure_media_path_ignores(self._media_server_ignore_paths)
            self._media_server_path_mappings = str(
                settings.media_server_path_mappings or ""
            ).strip()
            self._media_server_refresh_delay = max(
                0, int(settings.media_server_refresh_delay or 0)
            )
            self._emby_proxy_enabled = bool(
                settings.emby_proxy_enabled
            )
            self._emby_proxy_port = max(
                1, int(settings.emby_proxy_port or 3010)
            )
            self._emby_proxy_upstream = str(
                settings.emby_proxy_upstream or ""
            ).strip()
            self._emby_proxy_allowed_clients = str(
                settings.emby_proxy_allowed_clients or ""
            ).strip()
            self._emby_mediainfo_enabled = bool(
                settings.emby_mediainfo_enabled
            )
            self._platform_media_sync_enabled = bool(
                settings.platform_media_sync_enabled
            )
            self._platform_deep_delete_enabled = bool(
                settings.platform_deep_delete_enabled
            )
            self._platform_deep_delete_title_keywords = (
                self._normalize_deep_delete_title_keywords(
                    settings.platform_deep_delete_title_keywords
                )
            )
            if self._subscribe_handler:
                self._subscribe_handler._notify = self._notify
                self._subscribe_handler._notification_type = self._notification_type
            if self._sync_handler:
                self._sync_handler.update_notification_config(
                    notify=self._notify,
                    notification_type=self._notification_type,
                    media_server_refresh_enabled=self._media_server_refresh_enabled,
                    media_servers=self._media_servers,
                    media_server_path_mappings=self._media_server_path_mappings,
                    media_server_refresh_delay=self._media_server_refresh_delay,
                    emby_mediainfo_enabled=self._emby_mediainfo_enabled,
                )
            self._webhook_handler = WebhookHandler(
                enabled=self._webhook_enabled,
                url=self._webhook_url,
                method=self._webhook_method,
                timeout=self._webhook_timeout,
            )

    def _apply_base_config(self, settings: PluginSettings) -> None:
            self._enabled = settings.enabled
            self._show_sidebar_nav = bool(settings.show_sidebar_nav)
            self._agent_enabled = bool(settings.agent_enabled)
            self._direct_transfer_enabled = bool(
                settings.direct_transfer_enabled
            )
            self._title_subscribe_enabled = bool(
                settings.title_subscribe_enabled
            )
            self._subscribe_all_missing_seasons = bool(settings.subscribe_all_missing_seasons)
            self._subscribe_skip_season_zero = bool(settings.subscribe_skip_season_zero)
            try:
                self._subscribe_season_limit = max(0, int(settings.subscribe_season_limit))
            except (TypeError, ValueError):
                self._subscribe_season_limit = 0

            # 缺省保旧值：配置里没给 cron 时沿用当前值（settings.cron 是声明
            # 默认值，不能直接用；present 记录用户实际在场的键）。
            self._cron = (
                settings.cron if "cron" in settings.present else self._cron or ""
            ).strip()
            if self._cron and not self._cron_is_valid(self._cron):
                logger.warning(f"Cron 表达式无效：{self._cron}，已回退默认 0 18-23 * * *")
                self._cron = "0 18-23 * * *"

            self._auto_subscribe_enabled = bool(settings.auto_subscribe_enabled)
            self._auto_subscribe_onlyonce = bool(settings.auto_subscribe_onlyonce)
            self._auto_subscribe_cron = str(settings.auto_subscribe_cron or "0 8 * * *").strip()

            self._subscribe_filter_mode = settings.subscribe_filter_mode or "all"
            self._exclude_subscribes = settings.exclude_subscribes or []
            self._include_subscribes = settings.include_subscribes or []
            if self._subscribe_filter_mode == "include":
                logger.info(f"订阅过滤模式：指定模式，仅处理 {len(self._include_subscribes)} 个勾选订阅")

            self._checkin_cron = str(settings.checkin_cron or "10 8 * * *").strip()
            self._checkin_auto_retry = bool(settings.checkin_auto_retry)
            self._checkin_retry_count = max(1, min(10, int(settings.checkin_retry_count or 2)))
