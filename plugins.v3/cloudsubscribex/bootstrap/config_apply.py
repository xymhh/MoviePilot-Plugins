"""插件配置应用：搜索渠道与 TG 监控。

P3 第一步：从 ``CloudSubscribeX`` 入口抽出两个最长的配置应用方法，
行为不变；入口类继承本 mixin，外部仍可调 ``plugin._apply_*``。
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from app.log import logger

from ..core.config import CONCURRENCY_AND_COOLDOWN_PARAMS

logger = logger or logging.getLogger(__name__)


class ConfigApplyMixin:
    def _apply_search_config(self, config: Dict[str, Any]) -> None:
        # 延迟导入：这些模块会拉起 MoviePilot 宿主依赖，入口加载期不能碰。
        from ..core.services.upload_quota import UploadQuota, clamp_limit_gb
        from ..search.scanner import SearchSourceRegistry
        from ..search.types import ensure_magnet_for_cloud_policy
        from ..utils.http_client import build_proxy_url, validate_proxy_address
        from ..utils.magnet import configure_magnet_metadata_url

        # 搜索渠道的启用与优先级只读渠道库（channels.json），配置项
        # search_source_order 只保留为迁移来源，不再进入运行态。
        self._search_source_order = self.get_enabled_search_sources()
        if not self._search_source_order:
            registered_sources = {d.id for d in SearchSourceRegistry.get_definitions()}
            raw_order = config.get("search_source_order", []) or []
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

        raw_search_proxy = str(config.get("search_proxy", "") or "").strip()
        self._search_proxy_username = str(config.get("search_proxy_username", "") or "").strip()
        self._search_proxy_password = str(config.get("search_proxy_password", "") or "")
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
            config.get("cross_transfer_upload_proxy", "") or ""
        ).strip()
        # 插件没填时回落到 MP 自己的「网络设置」（PROXY_HOST），一处配置全站可用
        if not raw_upload_proxy:
            raw_upload_proxy = str(getattr(settings, "PROXY_HOST", "") or "").strip()
        upload_proxy_user = str(
            config.get("cross_transfer_upload_proxy_username", "") or ""
        ).strip()
        upload_proxy_pwd = str(
            config.get("cross_transfer_upload_proxy_password", "") or ""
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
            config.get("cross_transfer_daily_upload_limit_gb", CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_daily_upload_limit_gb"]["default"])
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
        configured_resource_order = config.get(
            "resource_type_order",
            ["115", "123", "quark", "alipan", "baidu", "magnet"],
        )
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
        # self 上（后于本函数），这里必须从 config 字典里读，不能读 self。
        download_policy = str(config.get("platform_download_policy", "block") or "block")
        self._resource_type_order, magnet_added = ensure_magnet_for_cloud_policy(
            self._resource_type_order, download_policy,
        )
        if magnet_added:
            logger.warning(
                "平台下载策略为 cloud，已自动把 Magnet 加入资源类型顺序"
                "（Magnet 走 115 离线下载接管）"
            )
        configured_metadata_url = str(config.get(
            "magnet_metadata_url_template",
            "https://itorrents.org/torrent/{info_hash}.torrent",
        ) or "").strip()
        self._magnet_metadata_url_template = configure_magnet_metadata_url(configured_metadata_url)
        if self._magnet_metadata_url_template != configured_metadata_url:
            logger.warning("Magnet元数据地址模板无效，已恢复默认iTorrents地址")

        self._search_cache_enabled = bool(config.get("search_cache_enabled", True))
        self._search_cache_ttl_minutes = max(1, min(int(config.get("search_cache_ttl_minutes", 30) or 30), 1440))
        self._search_concurrency = max(1, min(int(config.get("search_concurrency", 2) or 2), 5))
        self._search_source_timeout = max(5, min(int(config.get("search_source_timeout", 60) or 60), 120))
        self._search_circuit_breaker_enabled = bool(config.get("search_circuit_breaker_enabled", True))
        self._search_circuit_breaker_threshold = max(1, min(int(config.get("search_circuit_breaker_threshold", 3) or 3),
                                                            10))
        self._search_circuit_breaker_cooldown = max(10,
                                                    min(int(config.get("search_circuit_breaker_cooldown", 60) or 60),
                                                        600))

    def _apply_tg_monitor_config(self, config: Dict[str, Any]) -> None:
        """应用 TG 频道监控配置并启动/停止扫描线程。"""
        self._tg_monitor_enabled = bool(config.get("tg_monitor_enabled", False))
        try:
            self._tg_api_id = int(config.get("tg_api_id", 0) or 0)
        except (TypeError, ValueError):
            self._tg_api_id = 0
        self._tg_api_hash = str(config.get("tg_api_hash", "") or "").strip()
        self._tg_session = str(config.get("tg_session", "") or "").strip()
        self._tg_channels = self._split_multiline(config.get("tg_channels", ""))
        raw_channel_rules = config.get("tg_channel_rules", [])
        if isinstance(raw_channel_rules, str):
            self._tg_channel_rules = [raw_channel_rules] if raw_channel_rules.strip() else []
        elif isinstance(raw_channel_rules, (list, tuple)):
            self._tg_channel_rules = list(raw_channel_rules)
        else:
            self._tg_channel_rules = []
        self._tg_monitor_keywords = self._split_multiline(
            config.get("tg_monitor_keywords", "")
        )
        self._tg_monitor_exclude_keywords = self._split_multiline(
            config.get("tg_monitor_exclude_keywords", "")
        )
        try:
            scan_limit = int(config.get("tg_monitor_scan_limit", 20) or 20)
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
            interval = int(config.get("tg_monitor_interval_minutes", 10) or 10)
        except (TypeError, ValueError):
            interval = 10
        self._tg_monitor_interval_minutes = max(1, min(interval, 1440))
        try:
            max_items = int(config.get("tg_monitor_max_items", 500) or 500)
        except (TypeError, ValueError):
            max_items = 500
        self._tg_monitor_max_items = max(50, min(max_items, 5000))
        # 白名单模式下与本频道关注订阅无关的消息是否仍入池。
        # 默认 False：只保留最近 50 条供回补匹配，其余不进池，避免占满配额。
        quality_preferences = {
            "enabled": config.get("tg_quality_preference_enabled", True),
            "resolution_order": config.get(
                "tg_quality_resolution_order", "4K,1080P,720P"
            ),
            "hdr_order": config.get(
                "tg_quality_hdr_order", "DOLBY VISION,HDR10+,HDR10,HDR,SDR"
            ),
            "codec_order": config.get(
                "tg_quality_codec_order", "HEVC,AVC,AV1"
            ),
            "preferred_groups": config.get("tg_quality_preferred_groups", ""),
        }
        if self._tg_monitor_enabled and not (
                self._tg_api_id and self._tg_api_hash and self._tg_session):
            self._tg_monitor_enabled = False
            if config.get("tg_monitor_enabled"):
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
