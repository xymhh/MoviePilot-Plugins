"""Vue 页面需要的配置默认值和选项查询。"""

import datetime
from typing import Any, Dict, List

from app.db import SessionFactory
from app.db.subscribe_oper import SubscribeOper

try:
    from app.helper.mediaserver import MediaServerHelper
except ImportError:
    from app.application.mediaserver import MediaServerHelper
from app.log import logger
from app.schemas.types import MediaType

from ..domain.config_normalize import (
    clamp_auto_subscribe_dates,
    clamp_organize_schedule_interval_hours,
)
from .media import tmdb_id_of
from ..notify.templates import DEFAULT_TEMPLATES

DEFAULT_AUTO_SUBSCRIBE_USERNAME = "网盘订阅助手"


#: 并发与冷却集中参数表（1.12.20 Phase 1）：各值是唯一事实来源。
#: UIConfig.get_default_config() 与各 _apply_*_config 的兜底默认值都从这里取；
#: 数值一个都不许擅自改（改值要同步改这里与线上配置说明）。
#: kind: "risk" = 风控约束（防网盘封控/限流）, "speed" = 速度目标（提速）。
CONCURRENCY_AND_COOLDOWN_PARAMS: Dict[str, Dict[str, Any]] = {
    "cross_transfer_upload_concurrency": {
        "default": 2,
        "kind": "speed",
        "note": (
            "115 上传分片并发度（直传与本地上传共用）；"
            "0=单流顺序（最稳），>0 并发分片，上限 16；"
            "计划 §14：先从 2 起步实测，不要直接拉满"
        ),
    },
    "cross_transfer_upload_partsize_mb": {
        "default": 64,
        "kind": "speed",
        "note": "115 上传分片大小（MB）：5–512，越大建连次数越少，失败重传代价越大",
    },
    "cross_transfer_upload_breaker_threshold": {
        "default": 5,
        "kind": "risk",
        "note": "115 上传熔断阈值：连续失败几次后打开熔断器",
    },
    "cross_transfer_upload_breaker_cooldown_seconds": {
        "default": 300,
        "kind": "risk",
        "note": "115 上传熔断冷却秒数：打开后多久内新上传直接跳过",
    },
    "cross_transfer_max_concurrent": {
        "default": 2,
        "kind": "speed",
        "note": "同时转存任务数（并行度）；也约束同一时刻对 115 的并发压力",
    },
    "cross_transfer_backpressure_threshold": {
        "default": 2,
        "kind": "risk",
        "note": (
            "上传背压阈值：同时在途的非秒传文件数达到该值时暂停新下载，"
            "等上传完成再放行；0=关闭（老行为）；转存后整理开启时生效"
        ),
    },
    "subscription_concurrency": {
        "default": 2,
        "kind": "speed",
        "note": "订阅并发处理数",
    },
    "batch_interval": {
        "default": 3,
        "kind": "risk",
        "note": "批次间隔（秒）：批次之间停顿节流，避免连续请求打满 115",
    },
    "transfer_risk_cooldown": {
        "default": 1800,
        "kind": "risk",
        "note": "风控冷却（秒）：触发风控信号后静默时长",
    },
    "transfer_task_batch_size": {
        "default": 50,
        "kind": "speed",
        "note": "每批处理文件数（吞吐）；过大则单批 API 量大",
    },
    "cross_transfer_daily_upload_limit_gb": {
        "default": 900,
        "kind": "risk",
        "note": "每日真实上传上限（GB）：防 115 限流/封控；秒传命中 0 字节不计数",
    },
}

#: #46 driver：网盘驱动（driver/p115）新增配置键的唯一事实来源。
#: 429 退避三参数默认值等于 ``driver/p115/retry.py`` 里原有的硬编码
#: （初值 5 秒、2 倍、±20% 抖动、上限 60 秒）；限速
#: ``upload_rate_limit`` 默认 0 = 关，单位 MB/s，0.5–1000。
#: 这些键由 ``get_default_config()`` 引用，进 ``PLUGIN_CONFIG_KEYS``
#: 白名单；壳 ``_init_driver_p115`` 每次应用配置都重建驱动，改后
#: 重建驱动生效（熔断除外，熔断有 ``_sync_upload_breaker_config``
#: 热更新先例）。
DRIVER_429_AND_RATE_LIMIT_DEFAULTS: Dict[str, Any] = {
    #: 429/限流退避初值（秒），原硬编码 5.0。
    "upload_429_backoff_base_delay": 5.0,
    #: 429/限流退避指数底数，原硬编码 2.0。
    "upload_429_backoff_factor": 2.0,
    #: 429/限流退避上限（秒），原硬编码 60.0。
    "upload_429_backoff_max_delay": 60.0,
    #: 上传限速（MB/s），0 = 关闭（默认，与原来行为一致）。
    "upload_rate_limit": 0,
}

#: _apply_plugin_config 的 setattr 白名单（1.12.20 Phase 1）：非默认键部分。
#: 完整白名单见文件末尾 PLUGIN_CONFIG_KEYS = 默认键 + 本集合 + 签到后缀规则。
#: 本集合的来源：config.get 读过但不在默认值里的键（各网盘/搜索源凭据键、
#: 搜索源配置键）、normalize 迁移掉的历史键（block/takeover_platform_
#: downloads、unblock_*，normalize 会先删掉它们，进白名单只是兜底）、
#: 签到契约的 credential_keys（只出现在 definition 里，无 config.get 字面量）。
#: 带 "_" 前缀的键来自驱动 definition 对内部属性名的读取，正常配置里不会
#: 出现，列入仅作兜底。
PLUGIN_CONFIG_EXTRA_KEYS: frozenset[str] = frozenset({
    "_alipan_access_token",
    "_alipan_refresh_token",
    "_alipan_request_timeout",
    "_cookies",
    "_cross_transfer_upload_proxy",
    "_guangya_access_token",
    "_guangya_client_id",
    "_guangya_device_id",
    "_guangya_refresh_token",
    "_guangya_request_timeout",
    "_p123_request_timeout",
    "_p123_token",
    "_quark_checkin_url",
    "_quark_cookie",
    "_quark_request_timeout",
    "_search_cache_ttl_minutes",
    "_tianyi_access_token",
    "_tianyi_cookie",
    "_tianyi_refresh_token",
    "_tianyi_request_timeout",
    "_tianyi_session_key",
    "_transfer_risk_cooldown",
    "_yun139_authorization",
    "_yun139_request_timeout",
    "alipan_access_token",
    "alipan_refresh_token",
    "alipan_request_timeout",
    "animegarden_exclude_re",
    "apikey",
    "auto_subscribe_media_type",
    "block_platform_downloads",
    "channel",
    "checkin_auto_retry",
    "checkin_cron",
    "checkin_retry_count",
    "cookies",
    "upload_proxy",
    # 驱动配置与旧版迁移读取的键（driver/p115/__init__.py、core/p115diskx_migration.py）。
    "cookie",
    "timeout_enabled",
    "timeout_default",
    "timeout_slow",
    "dian115_email",
    "dian115_password",
    "exclude_keywords",
    "guangya_access_token",
    "guangya_client_id",
    "guangya_device_id",
    "guangya_refresh_token",
    "guangya_request_timeout",
    "hdhaven_password",
    "hdhaven_username",
    "hdhive_access_token",
    "hdhive_api_key",
    "hdhive_client_id",
    "hdhive_password",
    "hdhive_query_mode",
    "hdhive_refresh_token",
    "hdhive_request_interval",
    "hdhive_token_expires_at",
    "hdhive_username",
    "host",
    "juying_password",
    "juying_username",
    "keywords",
    "magnet_metadata_url_template",
    "p123_request_timeout",
    "p123_token",
    "pansou_cloud_types",
    "pinglian_password",
    "pinglian_username",
    "quark_checkin_url",
    "quark_cookie",
    "quark_request_timeout",
    "resource_type_order",
    "scan_limit",
    "takeover_platform_downloads",
    "tianyi_access_token",
    "tianyi_cookie",
    "tianyi_refresh_token",
    "tianyi_request_timeout",
    "tianyi_session_key",
    "unblock_end_time",
    "unblock_start_time",
    "woniu_password",
    "woniu_username",
    "yun139_authorization",
    "yun139_request_timeout",
})

#: 签到动态键后缀：各渠道的 {provider}_checkin_enabled / {provider}_checkin_mode
#: 由签到契约在运行期按渠道生成（见 checkin/registry.py），无法静态枚举。
# 网盘驱动的「转存路径 / 媒体库目录」由各驱动 definition 以 *_transfer_path /
# *_media_path 字段声明（如 quark_transfer_path、p115_media_path）。这些键不在
# static 默认配置里，靠 collect_definitions_defaults() 动态收集；但该收集在
# core.config 导入时执行，若驱动 definition 尚未注册（或收集异常）就会漏掉，
# 导致 _apply_plugin_config 的 setattr 白名单丢弃它们——表现为
# plugin._quark_transfer_path 缺失、跨盘暂存路径回退成 "/"（dev.30 线上实测：
# 夸克磁力转存后处理「在转存路径 / 未找到文件」）。按后缀兜底纳白名单。
PLUGIN_CONFIG_KEY_SUFFIXES: tuple[str, ...] = (
    "_checkin_enabled", "_checkin_mode",
    "_transfer_path", "_media_path",
)


class UIConfig:
    """提供 Vue 配置页所需的数据，不再保留旧 iframe/Vuetify 表单。"""

    @classmethod
    def get_default_config(cls) -> Dict[str, Any]:
        current_year = datetime.datetime.now().year
        current_month = datetime.datetime.now().month
        config: Dict[str, Any] = {
            "enabled": False,
            "show_sidebar_nav": True,
            "agent_enabled": True,
            "direct_transfer_enabled": True,
            "title_subscribe_enabled": True,
            "subscribe_all_missing_seasons": True,
            "subscribe_skip_season_zero": True,
            "subscribe_season_limit": 0,
            "notify": True,
            "notification_type": "Plugin",
            **DEFAULT_TEMPLATES,
            "webhook_enabled": False,
            "webhook_url": "",
            "webhook_method": "POST",
            "webhook_timeout": 10,
            "cron": "30 2,10,18 * * *",
            "auto_subscribe_enabled": False,
            "auto_subscribe_onlyonce": False,
            "auto_subscribe_cron": "0 8 * * *",
            "auto_subscribe_username": DEFAULT_AUTO_SUBSCRIBE_USERNAME,
            "auto_subscribe_notify": False,
            "auto_subscribe_skip_subscribed": True,
            "auto_subscribe_skip_history": True,
            "auto_subscribe_skip_library": True,
            "auto_subscribe_skip_season_zero": True,
            "auto_subscribe_proxy": "",
            "auto_subscribe_proxy_username": "",
            "auto_subscribe_proxy_password": "",
            "auto_subscribe_media_types": ["all"],
            "auto_subscribe_douban_enabled": False,
            "auto_subscribe_douban_ranks": ["movie-showing", "movie-hot"],
            "auto_subscribe_douban_proxy": False,
            "auto_subscribe_douban_limit": 30,
            "auto_subscribe_douban_min_vote": 6,
            "auto_subscribe_douban_min_year": current_year,
            "auto_subscribe_douban_min_month": current_month,
            "auto_subscribe_tmdb_enabled": False,
            "auto_subscribe_tmdb_ranks": ["trending", "movies", "tvs"],
            "auto_subscribe_tmdb_proxy": False,
            "auto_subscribe_tmdb_limit": 20,
            "auto_subscribe_tmdb_min_vote": 6,
            "auto_subscribe_tmdb_min_year": current_year,
            "auto_subscribe_tmdb_min_month": current_month,
            "auto_subscribe_bangumi_enabled": False,
            "auto_subscribe_bangumi_proxy": False,
            "auto_subscribe_bangumi_limit": 50,
            "auto_subscribe_bangumi_min_vote": 6,
            "auto_subscribe_bangumi_min_year": current_year,
            "auto_subscribe_bangumi_min_month": current_month,
            "auto_subscribe_anilist_enabled": False,
            "auto_subscribe_anilist_ranks": ["popular_this_season", "trending"],
            "auto_subscribe_anilist_proxy": False,
            "auto_subscribe_anilist_limit": 30,
            "auto_subscribe_anilist_min_vote": 6,
            "auto_subscribe_anilist_min_year": current_year,
            "auto_subscribe_anilist_min_month": current_month,
            "auto_subscribe_maoyan_enabled": False,
            "auto_subscribe_maoyan_base_url": "https://piaofang.maoyan.com",
            "auto_subscribe_maoyan_movie_box": True,
            "auto_subscribe_maoyan_web_platform_map": {"all": ["tv"]},
            "auto_subscribe_maoyan_platforms": ["all"],
            "auto_subscribe_maoyan_limit": 10,
            "auto_subscribe_maoyan_proxy": False,
            "auto_subscribe_maoyan_min_vote": 6,
            "auto_subscribe_maoyan_min_year": current_year,
            "auto_subscribe_maoyan_min_month": current_month,
            "auto_subscribe_netflix_enabled": False,
            "auto_subscribe_netflix_base_url": "https://www.netflix.com",
            "auto_subscribe_netflix_global": True,
            "auto_subscribe_netflix_global_dataset": "weekly",
            "auto_subscribe_netflix_global_media_types": [
                "Films (English)", "Films (Non-English)",
                "TV (English)", "TV (Non-English)",
            ],
            "auto_subscribe_netflix_country_selections": {},
            "auto_subscribe_netflix_limit": 10,
            "auto_subscribe_netflix_proxy": False,
            "auto_subscribe_netflix_min_vote": 6,
            "auto_subscribe_netflix_min_year": current_year,
            "auto_subscribe_netflix_min_month": current_month,
            "auto_subscribe_netflix_rich_metadata": False,
            "auto_subscribe_netflix_max_workers": 4,
            "auto_subscribe_netflix_use_cache": True,
            "auto_subscribe_mikan_enabled": False,
            "auto_subscribe_mikan_year": current_year,
            "auto_subscribe_mikan_season": "当前",
            "auto_subscribe_mikan_resolve_bangumi_id": True,
            "auto_subscribe_mikan_proxy": False,
            "auto_subscribe_mikan_limit": 100,
            "auto_subscribe_mikan_min_vote": 6,
            "auto_subscribe_mikan_min_year": current_year,
            "auto_subscribe_mikan_min_month": current_month,
            "auto_subscribe_mikan_base_urls": [
                "https://mikanani.me", "https://mikanime.tv"
            ],
            "cloud_drive": "115",
            # v1.30.0 阶段 4：organize_after_transfer 已退役（转存后整理恒开），
            # 不再是配置键；旧值由 normalize_plugin_config 静默丢弃。
            "mp_organize_after_share_save": True,
            "organize_subtitles": True,
            "subtitle_traditional_to_simplified": False,
            "video_extensions": [".mkv", ".mp4", ".avi", ".iso"],
            "subtitle_extensions": [
                ".srt", ".ass", ".ssa", ".vtt", ".sub", ".sup", ".idx", ".smi", ".mks",
            ],
            # 写盘类副作用一律默认关：避免新装即与 P115StrmHelper 等外部工具双写，
            # 也避免未填播放地址前缀时写出坏链接。
            # 阶段 C（产品文档 §4.6）：增量同步开——生成总开关与增量开关默认开，
            # 全量同步关（手动）。_apply_sync_config 的 get 默认值与这里保持一致，
            # 此前三处 True/False 打架是旧坑。
            "strm_generate_enabled": True,
            "strm_full_scan_enabled": False,
            "strm_full_scan_overwrite": False,
            "strm_full_scan_overwrite_mode": "smart",
            "strm_increment_enabled": True,
            "strm_increment_minutes": 10,
            "strm_increment_budget": 180,
            # 阶段 C：STRM 全量校准单次时间预算（秒），0=不限；此前是
            # __init__.py:332 的类属性 _strm_full_scan_budget（900），现做成配置键。
            "strm_full_scan_budget": 900,
            # ===== #46 strm：分享 STRM 补齐 + 失效清理 + 全量孤儿清扫 =====
            # 全量完成后清理孤儿（默认关）及附带选项。
            "strm_full_scan_cleanup_orphans": False,
            "strm_full_scan_cleanup_delete_nfo": False,
            "strm_full_scan_cleanup_delete_empty_dirs": False,
            # dev.19：115STRM 式同步范围——全量/增量目录对（本地目录#网盘目录，
            # 每行一对）与生成黑名单、remove_unless 清理。默认值依据 MP 目录
            # 配置（2026-12-05 真机核对：电影/剧集整理目标是 115 的
            # /Alist/影视/moviepilot/媒体库/电影|剧集；Emby 9 个库指
            # /media/strm/115网盘/ 下的电影/剧集子目录）。全量/增量只扫各
            # 自的目录对；目录对之外的绝不生成。
            "strm_full_sync_paths": [
                "/strm/115网盘/电影#/Alist/影视/moviepilot/媒体库/电影",
                "/strm/115网盘/剧集#/Alist/影视/moviepilot/媒体库/剧集",
            ],
            "strm_increment_sync_paths": [
                "/strm/115网盘/电影#/Alist/影视/moviepilot/媒体库/电影",
                "/strm/115网盘/剧集#/Alist/影视/moviepilot/媒体库/剧集",
            ],
            # dev.19：生成黑名单（抄 115STRM strm_generate_blacklist，默认空，
            # 即无内置关键词）：文件名含关键词（不区分大小写）时不生成新 STRM，
            # 已有的 .strm 不因此删除（期望登记在黑名单检查之前，115STRM 同款）。
            "strm_generate_blacklist": [],
            # dev.19：remove_unless 清理（抄 115STRM full_sync_remove_unless_*
            # / increment_sync_remove_unless_*，阈值 10 / 5 同款；两处默认值
            # 与 115STRM 不同：全量主开关与删空目录默认开——dev.19 就是为了
            # 让 Howard 手动跑一次全量（默认设置）清掉 dev.18 的越界 .strm，
            # 而 CSX 全量默认是手动触发（strm_full_scan_enabled 默认关），
            # 删空目录只删被清掉 .strm 掏空的父目录、到本地根为止；增量默认
            # 不清（115STRM 同款，定时任务里自动删风险大）。
            "strm_full_sync_remove_unless_strm": True,
            "strm_full_sync_cleanup_confirm_mode": "none",
            "strm_full_sync_remove_unless_dir": True,
            "strm_full_sync_remove_unless_file": False,
            "strm_full_sync_remove_unless_max_threshold": 10,
            "strm_full_sync_remove_unless_stable_threshold": 5,
            "strm_increment_sync_remove_unless_strm": False,
            "strm_increment_sync_remove_unless_dir": False,
            "strm_increment_sync_remove_unless_file": False,
            "strm_increment_sync_remove_unless_max_threshold": 10,
            "strm_increment_sync_remove_unless_stable_threshold": 5,
            # ===== dev.32 STRM2（目录镜像，方案 A）=====
            # 旧键 strm_generate_enabled / strm_full_scan_overwrite_mode /
            # strm_full_sync_cleanup_confirm_mode 保留读取兼容；新键在
            # domain.config_normalize.normalize_plugin_config 中迁移。
            "strm2_enabled": True,
            "strm2_pan_media_root": "",
            "strm2_mirror_root": "/strm/115网盘",
            "strm2_overwrite_mode": "smart",
            "strm2_remove_unless_strm": False,
            "strm2_remove_unless_dir": False,
            "strm2_remove_unless_file": False,
            "strm2_remove_unless_max_threshold": 20,
            "strm2_remove_unless_stable_threshold": 3,
            "strm2_cleanup_confirm_mode": "none",
            "strm2_increment_enabled": True,
            "strm2_increment_cron": "",
            "strm2_full_cron": "0 4 * * *",
            "strm2_min_file_size": 0,
            "strm2_media_server_refresh_enabled": True,
            "strm2_media_server_refresh_delay": 0,
            "strm2_emby_mediainfo_enabled": True,
            "strm2_full_batch_num": 200,
            "strm2_writer_buffer": 64,
            # 分享 STRM 生成：最小文件大小门槛（字节，0=不限，原版 CompareMinSize
            # 同款）；生成后入 MP 整理队列（默认关，纯本地逻辑）。
            "share_strm_min_file_size": 0,
            "share_strm_organize_after_generate": False,
            # 多分享配置表 + 定时分享同步：每项 {share_url, save_path, overwrite}。
            "share_strm_configs": [],
            "share_strm_sync_enabled": False,
            "share_strm_sync_cron": "0 6 * * *",
            # 分享 STRM 失效清理：清理目录（空=本地资源根目录）、删除模式
            # （confirm 默认进待确认队列 / immediate 直接删）、附带清理项、
            # 是否登记缺失媒体；定时默认关。
            "share_strm_cleanup_enabled": False,
            "share_strm_cleanup_cron": "0 5 * * 0",
            "share_strm_cleanup_paths": [],
            "share_strm_cleanup_delete_mode": "confirm",
            "share_strm_cleanup_delete_nfo": False,
            "share_strm_cleanup_delete_empty_dirs": False,
            "share_strm_cleanup_delete_organize_records": False,
            "share_strm_cleanup_register_missing_media": False,
            # ===== #46 strm 结束 =====
            # v1.30.0 阶段 4：organize_source_path 已退役（整理台源目录改
            # 为手动现选），不再是配置键；旧值由 normalize_plugin_config 静默丢弃。
            # 3.9.6 P0-9：网盘整理总开关，后端键先行落地，供整理组代码读取。
            "organize_enabled": True,
            "organize_max_files": 500,
            "organize_max_depth": 8,
            "organize_include_subtitles": True,
            "organize_conflict_policy": "skip",
            "organize_schedule_enabled": False,
            # 3.8.0：整理定时由 cron 改间隔（organize_schedule_interval_hours，
            # 默认 24 小时）。organize_schedule_cron 键保留定义，避免存量值
            # 变成“未知配置键”警告，但不再参与调度、不在 UI 显示。
            "organize_schedule_cron": "0 4 * * *",
            "organize_schedule_interval_hours": 24,
            "organize_schedule_auto_execute": True,
            "organize_schedule_notify": True,
            # 阶段 C：单次整理上限做成配置项（产品文档 §4.5：500 组/1000 目录/
            # 深度 8，数字可改）；增量扫描开关与整理完顺手生成 STRM 开关默认开。
            "organize_max_groups": 500,
            "organize_max_dirs": 1000,
            "organize_batch_size": 100,
            "organize_increment_enabled": True,
            "organize_generate_strm": True,
            "nfo_scrape_enabled": False,
            "image_scrape_enabled": False,
            # 只填「主机:端口」；端点由 TEMPLATE 补齐（内置 302 反代）。
            # 默认留空 = 未配置，开启生成时会明确报错而不是写出坏链接。
            "strm_base_url": "",
            "strm_url_template": (
                "{base_url}/api/v1/plugin/CloudSubscribeX/redirect"
                "?pickcode={pickcode}&file_name={file_name}"
            ),
            "media_server_refresh_enabled": True,
            "media_servers": [],
            "media_server_ignore_paths": "",
            "media_server_path_mappings": "",
            "media_server_refresh_delay": 0,
            # 内置 Emby 302 反代：独立端口，播放请求命中 STRM 时 302 到网盘 CDN。
            "emby_proxy_enabled": False,
            "emby_proxy_port": 3010,
            "emby_proxy_upstream": "",
            "emby_proxy_allowed_clients": "",
            "emby_mediainfo_enabled": False,
            "platform_media_sync_enabled": False,
            "platform_deep_delete_enabled": False,
            "platform_deep_delete_title_keywords": ["深度删除", "神医"],
            "timeout_enabled": True,
            "timeout_default_connect": 30,
            "timeout_default_pool": 15,
            "timeout_default_read": 60,
            "timeout_default_write": 60,
            "timeout_slow_connect": 30,
            "timeout_slow_pool": 15,
            "timeout_slow_read": 300,
            "timeout_slow_write": 300,
            # 3.9.7 P1-11：数据增强页存储模块选择（原型分段选择
            # “115网盘 u115 / 115网盘Plus”，默认 Plus）。本轮只做
            # 存储 + 下发 + 展示：115 驱动现行实现固定走 Plus
            # 存储（driver/p115/storage.py，DISK_NAME 115网盘Plus，
            # u115 只作查询降级），切换到 u115 的执行接线待后续；
            # 不要把本字段与既有的 u115 降级开关混用。
            "storage_module": "plus",
            # 3.9.7 P1-11：高级配置页日志级别（原型 select
            # DEBUG/INFO/WARNING/ERROR，默认 INFO）。本轮只做存储 +
            # 下发 + 展示；插件日志走 MP 共享 logger（app.log），
            # 改全局级别会影响宿主全部日志，执行接线待后续定夺。
            "log_level": "INFO",
            "search_source_order": ["pansou"],
            # 3.9.1：搜索顺序按复刻原型 12 行（见 search/types.py 的
            # RESOURCE_TYPE_ORDER）；默认只开启其中 6 个（115/123/夸克/
            # 阿里/百度/磁力），其余 6 个默认关闭、仍在顺序里占位，前端
            # 开关可随时打开。存量用户已保存的顺序不受影响。
            # 注意：这里写字面量，不从 search.types import 常量——
            # 测试脚手架 plugin_env 会把 cloudsubscribex 占位包绑到
            # 旧代源码目录，跨包 import 会误载另一代的 search/types（无此
            # 常量）导致 ImportError；常量唯一事实来源仍在
            # search/types.py 的 DEFAULT_ENABLED_RESOURCE_TYPES，两处
            # 由 tests/test_csx_prototype_restore_3_9_1.py 锁一致。
            "resource_type_order": ["115", "123", "quark", "alipan", "baidu", "magnet"],
            "search_proxy": "",
            "search_proxy_username": "",
            "search_proxy_password": "",
            # MP 自己拉合成种子用的内部地址：与 MP 同进程时默认 localhost 即可。
            "mp_base_url": "http://127.0.0.1:3000",
            "search_cache_enabled": True,
            "search_cache_ttl_minutes": 30,
            "search_concurrency": 2,
            "search_source_timeout": 60,
            "search_circuit_breaker_enabled": True,
            "search_circuit_breaker_threshold": 3,
            "search_circuit_breaker_cooldown": 60,
            "subscribe_filter_mode": "all",
            "exclude_subscribes": [],
            "include_subscribes": [],
            "block_system_subscribe": False,
            "takeover_new_subscribes": False,
            "platform_download_policy": "block",
            # 3.9.6 P0-4：原型平台下载策略四档（优先 115 / 优先本地下载 /
            # 仅 115 / 仅本地下载），默认优先 115。与上面三档不是同一语义，
            # 三档管接管期内 PT/RSS 下载行为，本键管订阅资源走 115 还是本地下载。
            "platform_download_strategy": "prefer_115",
            "block_start_time": "18:00",
            "block_end_time": "23:59",
            "transfer_task_batch_size": CONCURRENCY_AND_COOLDOWN_PARAMS["transfer_task_batch_size"]["default"],
            "cross_transfer_enabled": False,
            # 3.9.1：下载转存页“下载与直存”组两开关（复刻原型形态补回）。
            # 只存值、不分支、不改行为：路由由 Howard 2026-12-03 11:14
            # 架构定死——非 115 源一律下载到本地 /downloads/ 走 MP 整理链，
            # 115 分享一律直存转存目录；开关关掉后的行为待 Howard 定。
            "download_non115_to_local": True,
            "share_direct_to_staging": True,
            "cross_transfer_media_types": ["movie", "tv"],
            "cross_transfer_download_path": "/downloads",
            "cross_transfer_download_threads": 16,
            "cross_transfer_max_concurrent": CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_max_concurrent"]["default"],
            "cross_transfer_backpressure_threshold": CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_backpressure_threshold"]["default"],
            "cross_transfer_aria2_enabled": False,
            "cross_transfer_aria2_connections": 64,
            "cross_transfer_aria2_max_concurrent": 2,
            "cross_transfer_aria2_min_split_size": "1M",
            "cross_transfer_aria2_disk_cache": "32M",
            # Gopeed 第 1 步（2026-12-08）：宿主机 Gopeed（夸克扩展）高速下载。
            # 开关默认关（opt-in，Howard 2026-12-08 定：默认内置，验稳后再翻）；
            # 连接数默认 0 = 建任务时不显式传 opts.extra.connections，沿用
            # Gopeed 服务端全局设置——第 0 步实测值仍待定（令牌未到位），
            # 任何位置都不许写 256（V2 的 DEFAULT_CONNECTIONS = 256 是按
            # Gopeed 1.9.3 写的，已过期）；gopeed_download_path 是 Gopeed
            # 容器内的下载目录（默认 /app/Downloads），MP 侧是
            # cross_transfer_download_path（默认 /downloads）：两者是同一
            # 宿主目录，只是容器里名字不同，服务层建任务时翻译（2026-12-09
            # Copaw 评审：插件不该拿一个路径两边用），不能写死。
            "gopeed_enabled": False,
            "gopeed_url": "http://gopeed:9999",
            "gopeed_token": "",
            "gopeed_connections": 0,
            "gopeed_residue_cleanup": True,
            "gopeed_max_concurrent_tasks": 5,
            "gopeed_download_path": "/app/Downloads",
            "cross_transfer_direct_stream": True,
            "cross_transfer_upload_concurrency": CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_concurrency"]["default"],
            "cross_transfer_upload_partsize_mb": CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_partsize_mb"]["default"],
            "cross_transfer_upload_breaker_threshold": CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_breaker_threshold"]["default"],
            "cross_transfer_upload_breaker_cooldown_seconds": CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_breaker_cooldown_seconds"]["default"],
            # 3.2.0：115 上传引擎三档 + 上传后校验 + 断点续传（网盘页“上传引擎”组）。
            # 校验默认开，是 3.1.9 堵 0 字节假成功的防线，不可改默认。
            "upload_engine": "auto",
            "upload_verify_enabled": True,
            "upload_verify_retries": 2,
            "upload_resume_enabled": True,
            # #46 driver：429 退避三参数 + 上传限速（默认值见文件顶部
            # DRIVER_429_AND_RATE_LIMIT_DEFAULTS，与原硬编码一致）。
            "upload_429_backoff_base_delay": DRIVER_429_AND_RATE_LIMIT_DEFAULTS["upload_429_backoff_base_delay"],
            "upload_429_backoff_factor": DRIVER_429_AND_RATE_LIMIT_DEFAULTS["upload_429_backoff_factor"],
            "upload_429_backoff_max_delay": DRIVER_429_AND_RATE_LIMIT_DEFAULTS["upload_429_backoff_max_delay"],
            "upload_rate_limit": DRIVER_429_AND_RATE_LIMIT_DEFAULTS["upload_rate_limit"],
            "cross_transfer_rapid_miss_action": "abort",
            # 真实上传 115 的代理（空=直连，只作用于 115 上传/API）
            "cross_transfer_upload_proxy": "",
            "cross_transfer_upload_proxy_username": "",
            "cross_transfer_upload_proxy_password": "",
            # 每日真实上传字节上限（GB），硬 clamp 1..900；秒传命中 0 字节不计数
            "cross_transfer_daily_upload_limit_gb": CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_daily_upload_limit_gb"]["default"],
            "cross_transfer_residue_cleanup": True,
            # 1.32.0：真名落盘媒体残留的保留期（小时）。1.12.1 起下载即用目标名
            # 落盘、文件名没有 hash，旧清理规则匹配不到；这里给独立保留期，
            # 0 = 关闭这条清理路径。合法区间 0~168。
            "cross_transfer_real_name_retention_hours": 24,
            "subscription_concurrency": CONCURRENCY_AND_COOLDOWN_PARAMS["subscription_concurrency"]["default"],
            "batch_size": 20,
            "batch_interval": CONCURRENCY_AND_COOLDOWN_PARAMS["batch_interval"]["default"],
            "transfer_risk_cooldown": CONCURRENCY_AND_COOLDOWN_PARAMS["transfer_risk_cooldown"]["default"],
            "skip_other_season_dirs": True,
            "cross_season_path_guard": True,
            "enable_cloud_upgrade": False,
            "enable_pt_upgrade": False,
            # 1.35.0：上传到「待整理目录」后由 CS 自己整理到媒体库（默认关，灰度）。
            # 开 = 跨盘上传落在 organize_staging_path（空则回退 p115_transfer_path），
            # 整理由 OrganizeService 完成，不再依赖 MP 整理链与 115 存储适配器。
            "organize_after_upload": False,
            "organize_staging_path": "",
            # 3.9.1：未识别文件隔离子目录名（复刻原型整理页“待整理与未识别
            # 目录”组）。整理把识别不了的文件挪到 <源>/<本值>/<原目录名>/，
            # 扫描时跳过已在该目录下的条目；默认 _未识别，与旧写死值一致。
            "organize_quarantine_dir": "_未识别",
            # 整理成功后清掉待整理目录里的空子目录。
            "organize_staging_cleanup": True,
            "upgrade_mode": "largest",
            "episode_dedup_enabled": True,
            # media_exists 守卫：转存入口查媒体服务器（Emby/Jellyfin/Plex），
            # 已在库但不在当前季目录的集直接跳过（宝珠 E21 经 MP 整理进另一目录
            # 后又被重复下载的盲点）；默认开，115STRM 默认关是它的弱点。
            "media_exists_guard_enabled": True,
            "verify_landed_enabled": True,
            "prefer_template_named_version": True,
            "quality_min_gain_percent": 10,
            # 每轮订阅任务最多洗版多少集（0=不限）；缺集永远排在这些之前
            "upgrade_episode_limit": 0,
            "quality_min_gain_mb": 200,
            "upgrade_subscribe_ids": [],
            "local_resource_path": "",
            "type_folder_enabled": False,
            "type_folder_movie": "电影",
            "type_folder_tv": "剧集",
            "self_heal_interval": 10,
            "anime_pack_preferred": True,
            "offline_timeout": 30,
            # 冷启动注册表可能尚未加载签到字段；这两键须先进入静态白名单，
            # 才能在初始化搜索 handler 前保留用户的转盘设置。默认值与渠道声明一致。
            "dian115_lottery_enabled": False,
            "dian115_lottery_count": 1,
            # TG 频道监控：用用户自己的 TG API（api_id/api_hash + 登录会话）读频道消息，
            # 抽取网盘分享链接后进入「频道监控」页，人工或自动转存。
            "tg_monitor_enabled": False,
            "tg_api_id": 0,
            "tg_api_hash": "",
            "tg_session": "",
            "tg_channels": "",
            "tg_channel_rules": [],
            "tg_monitor_keywords": "",
            "tg_monitor_exclude_keywords": "",
            "tg_monitor_scan_limit": 20,
            "tg_monitor_interval_minutes": 10,
            "tg_monitor_max_items": 500,
            "period_episode_rules": "",
            # 白名单模式下，与本频道关注订阅无关的消息是否仍进池子。
            # 关闭（默认）时只保留最近 50 条供回补匹配，其余不入池 ——
            # 否则频道里大量无关资源会把 500 条配额占满。
            # 频道监控全局画质偏好（所有频道共用）：只做软偏好，同集先转
            # 最优画质，低画质保留兜底；识别不到画质默认放行。
            "tg_quality_preference_enabled": True,
            "tg_quality_resolution_order": "4K,1080P,720P",
            "tg_quality_hdr_order": "DOLBY VISION,HDR10+,HDR10,HDR,SDR",
            "tg_quality_codec_order": "HEVC,AVC,AV1",
            "tg_quality_preferred_groups": "",
        }
        try:
            dynamic_defaults = cls.collect_definitions_defaults()
            for key, val in dynamic_defaults.items():
                config.setdefault(key, val)
        except Exception as error:
            logger.debug(f"合并自描述渠道默认配置异常: {error}", exc_info=True)
        return config

    @classmethod
    def collect_definitions_defaults(cls) -> Dict[str, Any]:
        """根据已注册的网盘驱动、搜索渠道和签到契约定义，自动收集所有字段的默认值配置。"""
        defaults: Dict[str, Any] = {}

        # 1. 扫描网盘驱动声明的字段默认值
        try:
            from ..domain.driver_registry import DriverRegistry  # P5-4：注册表已搬 domain
            for driver_cls in DriverRegistry.get_definitions():
                for group in driver_cls.get_config_groups():
                    for field in group.fields:
                        cls._extract_field_default(defaults, field)
        except Exception as error:
            logger.debug(f"从网盘驱动提取默认配置异常: {error}", exc_info=True)

        # 2. 扫描搜索渠道声明的字段默认值
        try:
            from ..search_core.scanner import SearchSourceRegistry
            for source_cls in SearchSourceRegistry.get_definitions():
                for group in source_cls.get_config_groups():
                    for field in group.fields:
                        cls._extract_field_default(defaults, field)
        except Exception as error:
            logger.debug(f"从搜索渠道提取默认配置异常: {error}", exc_info=True)

        # 3. 扫描签到提供方声明的契约与字段默认值
        try:
            from ..domain.checkin_registry import get_checkin_definitions  # P5-5：改读 domain 端口
            for defn in get_checkin_definitions().values():
                if defn.key:
                    # 产品文档 §4.10：115 / 夸克 / HDHive 默认开，其余 5 个默认关。
                    defaults.setdefault(
                        f"{defn.key}_checkin_enabled",
                        defn.key in {"p115", "quark", "hdhive"},
                    )
                    if getattr(defn, "modes", None):
                        defaults.setdefault(f"{defn.key}_checkin_mode", defn.modes[0] if defn.modes else "normal")
                if defn.group and defn.group.fields:
                    for field in defn.group.fields:
                        cls._extract_field_default(defaults, field)
        except Exception as error:
            logger.debug(f"从签到契约提取默认配置异常: {error}", exc_info=True)

        return defaults

    @staticmethod
    def _extract_field_default(defaults: Dict[str, Any], field: Any) -> None:
        key = getattr(field, "key", "")
        if not key or key in defaults:
            return
        ftype = getattr(field, "type", "text")
        if ftype in ("account", "test-source", "hdhive-oauth"):
            return

        if getattr(field, "default", None) is not None:
            defaults[key] = field.default
            return

        if ftype == "switch":
            defaults[key] = False
        elif ftype == "cloud-directory":
            defaults[key] = "/"
        elif ftype in ("priority-order", "tags", "channels", "plugins"):
            defaults[key] = []
        elif ftype == "online-documents":
            defaults[key] = [{"url": "", "resource_types": []}]
        elif ftype == "select":
            options = getattr(field, "options", None)
            if options and isinstance(options, list) and options[0].get("value") is not None:
                defaults[key] = options[0]["value"]
            else:
                defaults[key] = ""
        elif ftype == "number":
            defaults[key] = getattr(field, "min", 0) or 0
        else:
            defaults[key] = ""
    @staticmethod
    def normalize_auto_subscribe_dates(config: Dict[str, Any]) -> None:
        # 唯一实现在 core/config_normalize.py：clamp_auto_subscribe_dates
        #（年份 <= 0、月份不在 1–12 时钳制到当前年月；这里只保留入口名，
        # 供 core/api/config.py 的校验端点调用）。
        clamp_auto_subscribe_dates(config)

    @staticmethod
    def _subscribes() -> list:
        try:
            with SessionFactory() as db:
                return SubscribeOper(db=db).list("N,R") or []
        except Exception as error:
            logger.error(f"获取订阅列表失败: {error}")
            return []

    @staticmethod
    def get_subscribe_options_grouped() -> List[Dict[str, Any]]:
        items = []
        for subscribe in UIConfig._subscribes():
            is_movie = subscribe.type == MediaType.MOVIE.value
            group = "电影订阅" if is_movie else "电视剧订阅"
            prefix = "[电影]" if is_movie else "[电视剧]"
            suffix = f" ({subscribe.year})" if subscribe.year else ""
            season = f" S{subscribe.season or 1}" if subscribe.type == MediaType.TV.value else ""
            items.append(
                {
                    "title": f"{prefix} {subscribe.name}{suffix}{season}",
                    "value": subscribe.id,
                    "group": group,
                    "name": subscribe.name,
                    "year": subscribe.year,
                    "media_type": "movie" if is_movie else "tv",
                    "tmdb_id": tmdb_id_of(subscribe),
                    "season": subscribe.season if not is_movie else None,
                }
            )
        return items

    @staticmethod
    def get_media_server_options() -> List[Dict[str, Any]]:
        try:
            return [
                {"title": config.name, "value": config.name, "type": config.type}
                for config in MediaServerHelper().get_configs().values()
            ]
        except Exception as error:
            logger.error(f"获取媒体服务器列表失败: {error}")
            return []

    @staticmethod
    def normalize_config(target: Dict[str, Any]) -> Dict[str, Any]:
        """集中处理配置清洗、赋初值、字符串与数组拆分转换，解耦前端。"""
        if not isinstance(target, dict):
            return {}
        import re

        if not str(target.get("auto_subscribe_username") or "").strip():
            target["auto_subscribe_username"] = DEFAULT_AUTO_SUBSCRIBE_USERNAME

        # 自动追更起算年月钳制：唯一实现在 core/config_normalize.py
        #（clamp_auto_subscribe_dates），这里只调它。
        clamp_auto_subscribe_dates(target)
        # 历史模板迁移（2026-12-10）：旧版把 STRM 内容模板写成
        # {base_url}/d/{pickcode}?/{file_name}（/d/ 不是任何已注册的播放端点，
        # 返回 MP 前端 HTML，Emby 探测不出媒体信息）。统一迁移到内置
        # /redirect 端点。只迁移确认为历史形态的模板，不覆盖用户自定义。
        legacy_template_prefix = "{base_url}/d/{pickcode}"
        raw_template = str(target.get("strm_url_template") or "").strip()
        if raw_template.startswith(legacy_template_prefix):
            migrated = (
                "{base_url}/api/v1/plugin/CloudSubscribeX/redirect"
                "?pickcode={pickcode}&file_name={file_name}"
            )
            target["strm_url_template"] = migrated

        # 3.8.0：整理定时间隔钳制到 1–168 小时（唯一实现在
        # core/config_normalize.py，这里只调它）。
        if "organize_schedule_interval_hours" in target:
            target["organize_schedule_interval_hours"] = (
                clamp_organize_schedule_interval_hours(
                    target.get("organize_schedule_interval_hours")
                )
            )

        mikan_urls = target.get("auto_subscribe_mikan_base_urls")
        if isinstance(mikan_urls, str):
            target["auto_subscribe_mikan_base_urls"] = [
                u.strip() for u in re.split(r"[\n,，]+", mikan_urls) if u.strip()
            ]
        elif not isinstance(mikan_urls, list) or not mikan_urls:
            target["auto_subscribe_mikan_base_urls"] = ["https://mikanani.me", "https://mikanime.tv"]

        default_fansub_order = ["LoliHouse", "VCB-Studio", "喵萌奶茶|Nekomoe", "Nix-Raws", r"\bANI\b|ANi"]
        if not isinstance(target.get("mikan_fansub_order"), list) or not target["mikan_fansub_order"]:
            target["mikan_fansub_order"] = list(default_fansub_order)
        if not isinstance(target.get("animegarden_fansub_order"), list) or not target["animegarden_fansub_order"]:
            target["animegarden_fansub_order"] = list(default_fansub_order)

        default_no_subs_re = r"无字幕|無字幕|无字版|偏字版|生肉|\b(?:unsubbed|no[ ._-]*subs?|subtitle[ ._-]*free)\b"
        default_chinese_re = r"简[体體繁中]|簡[体體繁中]|繁[体體简簡中]|中[日英双雙文]|[简簡繁]日|\b(?:CHS|CHT|BIG5|GB|SC|TC|ZH|CHI|ZHO)(?:\b|_)"
        default_exclude_re = r"720[pP]|480[pP]|特别篇|特別篇|\b(?:SP|OVA|OAD)\d*|\b\d+\s*-\s*\d+\b"

        if not target.get("mikan_no_subs_re"):
            target["mikan_no_subs_re"] = default_no_subs_re
        if not target.get("mikan_chinese_re"):
            target["mikan_chinese_re"] = default_chinese_re
        if not target.get("mikan_exclude_re"):
            target["mikan_exclude_re"] = default_exclude_re

        if not target.get("animegarden_no_subs_re"):
            target["animegarden_no_subs_re"] = default_no_subs_re
        if not target.get("animegarden_chinese_re"):
            target["animegarden_chinese_re"] = default_chinese_re
        if not target.get("animegarden_exclude_re"):
            target["animegarden_exclude_re"] = default_exclude_re

        if not str(target.get("cross_transfer_download_path") or "").strip():
            target["cross_transfer_download_path"] = "/downloads"

        # 1.35.0：待整理目录统一成 /a/b 形式（去尾斜杠），空串表示回退。
        target["organize_staging_path"] = str(
            target.get("organize_staging_path") or ""
        ).strip().rstrip("/")

        # 1.32.0：真名媒体残留保留期，非法值回落默认 24 小时，clamp 0~168（0=关）。
        try:
            real_name_hours = int(target.get("cross_transfer_real_name_retention_hours", 24))
        except (TypeError, ValueError):
            real_name_hours = 24
        target["cross_transfer_real_name_retention_hours"] = max(0, min(real_name_hours, 168))

        online_docs = target.get("online_docs")
        if not isinstance(online_docs, list) or not online_docs:
            legacy_urls = target.get("online_docs_urls") or []
            if isinstance(legacy_urls, str):
                legacy_urls = [u.strip() for u in re.split(r"[,，\n]+", legacy_urls) if u.strip()]
            legacy_types = target.get("online_docs_resource_types") or []
            if not isinstance(legacy_types, list):
                legacy_types = []
            target["online_docs"] = [
                {"url": url, "resource_types": list(legacy_types)}
                for url in legacy_urls if url
            ]
        if not target["online_docs"]:
            target["online_docs"].append({"url": "", "resource_types": []})
        target["online_docs_urls"] = []
        target["online_docs_resource_types"] = []

        for key in list(target.keys()):
            if key == "search_source_order" or key.endswith(
                    ("_channels", "_plugins", "_filter_include", "_filter_exclude")):
                val = target.get(key)
                if isinstance(val, str):
                    target[key] = [v.strip() for v in re.split(r"[,，\n]+", val) if v.strip()]
                elif not isinstance(val, list):
                    target[key] = []

        # dev.19：STRM 目录对与黑名单——字符串按行切（目录对里含 # 与 /、
        # 关键词里可含空格/逗号，都不能按逗号/空白切）、列表逐项 strip；
        # 非法类型回落空列表（服务侧按“未配”走旧单根；remove_unless 要求
        # 至少一对，空列表一律不删）。
        for _list_key in (
            "strm_full_sync_paths", "strm_increment_sync_paths",
            "strm_generate_blacklist",
        ):
            _raw = target.get(_list_key)
            if isinstance(_raw, str):
                target[_list_key] = [
                    line.strip() for line in _raw.splitlines() if line.strip()
                ]
            elif isinstance(_raw, (list, tuple)):
                target[_list_key] = [
                    str(item or "").strip()
                    for item in _raw if str(item or "").strip()
                ]
            elif _raw is not None:
                target[_list_key] = []

        def _clean_ext_list(raw_val, defaults):
            if isinstance(raw_val, str):
                items = re.split(r"[,，\n\s]+", raw_val)
            elif isinstance(raw_val, (list, set, tuple)):
                items = list(raw_val)
            else:
                return list(defaults)
            result = []
            seen = set()
            for item in items:
                ext = str(item or "").strip().lower()
                if not ext:
                    continue
                if not ext.startswith("."):
                    ext = f".{ext}"
                if ext not in seen:
                    seen.add(ext)
                    result.append(ext)
            return result if result else list(defaults)

        target["video_extensions"] = _clean_ext_list(
            target.get("video_extensions"), [".mkv", ".mp4", ".avi", ".iso"]
        )
        target["subtitle_extensions"] = _clean_ext_list(
            target.get("subtitle_extensions"),
            [".srt", ".ass", ".ssa", ".vtt", ".sub", ".sup", ".idx", ".smi", ".mks"],
        )

        return target


#: _apply_plugin_config 的 setattr 白名单（1.12.20 Phase 1）：只允许已知
#: 的插件配置键落到实例属性上。= UIConfig.get_default_config() 的全部顶层键
#: + PLUGIN_CONFIG_EXTRA_KEYS。未知键由循环直接忽略并记 warning，绝不抛错。
PLUGIN_CONFIG_KEYS: frozenset[str] = (
    frozenset(UIConfig.get_default_config()) | PLUGIN_CONFIG_EXTRA_KEYS
)


def is_plugin_config_key(key: str) -> bool:
    """判定配置键是否在白名单内（含签到动态键后缀规则）。"""
    name = str(key or "")
    if not name:
        return False
    if name in PLUGIN_CONFIG_KEYS:
        return True
    return name.endswith(PLUGIN_CONFIG_KEY_SUFFIXES)
