"""CSX 插件配置（P4：配置收敛）。

一个 Settings dataclass 收拢全部插件配置键（335 个），启动时在
_apply_plugin_config 里解析一次（PluginSettings.from_config），向下传对象；
application 层禁止用字符串键访问配置。

默认值唯一事实来源仍是 core.config.get_default_config()：from_config
运行时调它取默认值（动态的当前年/月、通知模板 ** 展开都在里面），
再叠加 normalize 后的用户配置。下面字段的默认值只是直接构造
PluginSettings() 时的兜底：参数表键与模板键直接引用表/模板，
年/月键用 default_factory 现算；测试 test_plugin_settings.py
校验两者一致，漂移会被抓出来。

以下 3 处声明默认值与旧调用点兜底不一致，以声明默认值为准：
- notify：声明 True，旧调用点兜底 False
- cross_transfer_download_path：声明 '/downloads'，旧调用点兜底 ''
- search_source_order：声明 ['pansou']，旧调用点兜底 []
（宿主存量配置里这三键早已有值，兜底本就走不到；只影响全新安装缺键的边缘情形。）

本文件由 scripts/generate_plugin_settings.py 生成，不要手改；
改配置键请先改 core/config.py 再重新生成。
"""

from __future__ import annotations

import copy
import datetime
from dataclasses import dataclass, field, fields as _dc_fields
from typing import Any, Dict, FrozenSet, List

from ..core.config import (
    CONCURRENCY_AND_COOLDOWN_PARAMS,
    DEFAULT_AUTO_SUBSCRIBE_USERNAME,
    DRIVER_429_AND_RATE_LIMIT_DEFAULTS,
    UIConfig,
)
from ..domain.config_normalize import normalize_plugin_config
from ..notify.templates import DEFAULT_TEMPLATES


def _current_year() -> int:
    return datetime.datetime.now().year


def _current_month() -> int:
    return datetime.datetime.now().month


# 不在 get_default_config() 里的键（白名单 extra 键）的默认值，
# 来源：调用点 config.get 的默认值 / or 兜底 / 参数表。
_EXTRA_DEFAULTS: Dict[str, Any] = {
    "alipan_access_token": '',
    "alipan_refresh_token": '',
    "alipan_request_timeout": 30,
    "animegarden_exclude_re": '',
    "auto_subscribe_media_type": None,
    "checkin_auto_retry": True,
    "checkin_cron": '10 8 * * *',
    "checkin_retry_count": 2,
    "dian115_email": '',
    "dian115_password": '',
    "exclude_keywords": [],
    "guangya_access_token": '',
    "guangya_client_id": '',
    "guangya_device_id": '',
    "guangya_refresh_token": '',
    "guangya_request_timeout": 30,
    "hdhaven_password": '',
    "hdhaven_username": '',
    "hdhive_access_token": '',
    "hdhive_api_key": '',
    "hdhive_client_id": '',
    "hdhive_password": '',
    "hdhive_query_mode": 'web',
    "hdhive_refresh_token": '',
    "hdhive_request_interval": 5,
    "hdhive_token_expires_at": 0,
    "hdhive_username": '',
    "juying_password": '',
    "juying_username": '',
    "magnet_metadata_url_template": 'https://itorrents.org/torrent/{info_hash}.torrent',
    "p123_request_timeout": 30,
    "p123_token": '',
    "pinglian_password": '',
    "pinglian_username": '',
    "quark_checkin_url": '',
    "quark_cookie": '',
    "quark_request_timeout": 30,
    "tianyi_access_token": '',
    "tianyi_cookie": '',
    "tianyi_refresh_token": '',
    "tianyi_request_timeout": 30,
    "tianyi_session_key": '',
    "woniu_password": '',
    "woniu_username": '',
    "yun139_authorization": '',
    "yun139_request_timeout": 60,
}


@dataclass
class PluginSettings:
    """CSX 插件全部配置（扁平，一字段一键）。"""

    # --- 搜索 ---
    anime_pack_preferred: bool = True
    animegarden_exclude_re: str = _EXTRA_DEFAULTS["animegarden_exclude_re"]
    hdhive_access_token: str = _EXTRA_DEFAULTS["hdhive_access_token"]
    hdhive_api_key: str = _EXTRA_DEFAULTS["hdhive_api_key"]
    hdhive_client_id: str = _EXTRA_DEFAULTS["hdhive_client_id"]
    hdhive_password: str = _EXTRA_DEFAULTS["hdhive_password"]
    hdhive_query_mode: str = _EXTRA_DEFAULTS["hdhive_query_mode"]
    hdhive_refresh_token: str = _EXTRA_DEFAULTS["hdhive_refresh_token"]
    hdhive_request_interval: int = _EXTRA_DEFAULTS["hdhive_request_interval"]
    hdhive_token_expires_at: int = _EXTRA_DEFAULTS["hdhive_token_expires_at"]
    hdhive_username: str = _EXTRA_DEFAULTS["hdhive_username"]
    magnet_metadata_url_template: str = _EXTRA_DEFAULTS["magnet_metadata_url_template"]
    resource_type_order: List[Any] = field(default_factory=lambda: ['115', '123', 'quark', 'alipan', 'baidu', 'magnet'])
    search_cache_enabled: bool = True
    search_cache_ttl_minutes: int = 30
    search_circuit_breaker_cooldown: int = 60
    search_circuit_breaker_enabled: bool = True
    search_circuit_breaker_threshold: int = 3
    search_concurrency: int = 2
    search_proxy: str = ''
    search_proxy_password: str = ''
    search_proxy_username: str = ''
    search_source_order: List[Any] = field(default_factory=lambda: ['pansou'])
    search_source_timeout: int = 60

    # --- 订阅 ---
    auto_subscribe_anilist_enabled: bool = False
    auto_subscribe_anilist_limit: int = 30
    auto_subscribe_anilist_min_month: int = field(default_factory=_current_month)
    auto_subscribe_anilist_min_vote: int = 6
    auto_subscribe_anilist_min_year: int = field(default_factory=_current_year)
    auto_subscribe_anilist_proxy: bool = False
    auto_subscribe_anilist_ranks: List[Any] = field(default_factory=lambda: ['popular_this_season', 'trending'])
    auto_subscribe_bangumi_enabled: bool = False
    auto_subscribe_bangumi_limit: int = 50
    auto_subscribe_bangumi_min_month: int = field(default_factory=_current_month)
    auto_subscribe_bangumi_min_vote: int = 6
    auto_subscribe_bangumi_min_year: int = field(default_factory=_current_year)
    auto_subscribe_bangumi_proxy: bool = False
    auto_subscribe_cron: str = '0 8 * * *'
    auto_subscribe_douban_enabled: bool = False
    auto_subscribe_douban_limit: int = 30
    auto_subscribe_douban_min_month: int = field(default_factory=_current_month)
    auto_subscribe_douban_min_vote: int = 6
    auto_subscribe_douban_min_year: int = field(default_factory=_current_year)
    auto_subscribe_douban_proxy: bool = False
    auto_subscribe_douban_ranks: List[Any] = field(default_factory=lambda: ['movie-showing', 'movie-hot'])
    auto_subscribe_enabled: bool = False
    auto_subscribe_maoyan_base_url: str = 'https://piaofang.maoyan.com'
    auto_subscribe_maoyan_enabled: bool = False
    auto_subscribe_maoyan_limit: int = 10
    auto_subscribe_maoyan_min_month: int = field(default_factory=_current_month)
    auto_subscribe_maoyan_min_vote: int = 6
    auto_subscribe_maoyan_min_year: int = field(default_factory=_current_year)
    auto_subscribe_maoyan_movie_box: bool = True
    auto_subscribe_maoyan_platforms: List[Any] = field(default_factory=lambda: ['all'])
    auto_subscribe_maoyan_proxy: bool = False
    auto_subscribe_maoyan_web_platform_map: Dict[str, Any] = field(default_factory=lambda: {'all': ['tv']})
    auto_subscribe_media_type: Any = _EXTRA_DEFAULTS["auto_subscribe_media_type"]
    auto_subscribe_media_types: List[Any] = field(default_factory=lambda: ['all'])
    auto_subscribe_mikan_base_urls: List[Any] = field(default_factory=lambda: ['https://mikanani.me', 'https://mikanime.tv'])
    auto_subscribe_mikan_enabled: bool = False
    auto_subscribe_mikan_limit: int = 100
    auto_subscribe_mikan_min_month: int = field(default_factory=_current_month)
    auto_subscribe_mikan_min_vote: int = 6
    auto_subscribe_mikan_min_year: int = field(default_factory=_current_year)
    auto_subscribe_mikan_proxy: bool = False
    auto_subscribe_mikan_resolve_bangumi_id: bool = True
    auto_subscribe_mikan_season: str = '当前'
    auto_subscribe_mikan_year: int = field(default_factory=_current_year)
    auto_subscribe_netflix_base_url: str = 'https://www.netflix.com'
    auto_subscribe_netflix_country_selections: Dict[str, Any] = field(default_factory=lambda: {})
    auto_subscribe_netflix_enabled: bool = False
    auto_subscribe_netflix_global: bool = True
    auto_subscribe_netflix_global_dataset: str = 'weekly'
    auto_subscribe_netflix_global_media_types: List[Any] = field(default_factory=lambda: ['Films (English)', 'Films (Non-English)', 'TV (English)', 'TV (Non-English)'])
    auto_subscribe_netflix_limit: int = 10
    auto_subscribe_netflix_max_workers: int = 4
    auto_subscribe_netflix_min_month: int = field(default_factory=_current_month)
    auto_subscribe_netflix_min_vote: int = 6
    auto_subscribe_netflix_min_year: int = field(default_factory=_current_year)
    auto_subscribe_netflix_proxy: bool = False
    auto_subscribe_netflix_rich_metadata: bool = False
    auto_subscribe_netflix_use_cache: bool = True
    auto_subscribe_notify: bool = False
    auto_subscribe_onlyonce: bool = False
    auto_subscribe_proxy: str = ''
    auto_subscribe_proxy_password: str = ''
    auto_subscribe_proxy_username: str = ''
    auto_subscribe_skip_history: bool = True
    auto_subscribe_skip_library: bool = True
    auto_subscribe_skip_season_zero: bool = True
    auto_subscribe_skip_subscribed: bool = True
    auto_subscribe_tmdb_enabled: bool = False
    auto_subscribe_tmdb_limit: int = 20
    auto_subscribe_tmdb_min_month: int = field(default_factory=_current_month)
    auto_subscribe_tmdb_min_vote: int = 6
    auto_subscribe_tmdb_min_year: int = field(default_factory=_current_year)
    auto_subscribe_tmdb_proxy: bool = False
    auto_subscribe_tmdb_ranks: List[Any] = field(default_factory=lambda: ['trending', 'movies', 'tvs'])
    auto_subscribe_username: str = DEFAULT_AUTO_SUBSCRIBE_USERNAME
    direct_transfer_enabled: bool = True
    exclude_subscribes: List[Any] = field(default_factory=lambda: [])
    include_subscribes: List[Any] = field(default_factory=lambda: [])
    subscribe_all_missing_seasons: bool = True
    subscribe_filter_mode: str = 'all'
    subscribe_season_limit: int = 0
    subscribe_skip_season_zero: bool = True
    takeover_new_subscribes: bool = False
    title_subscribe_enabled: bool = True

    # --- 转存与上传 ---
    batch_interval: int = CONCURRENCY_AND_COOLDOWN_PARAMS["batch_interval"]["default"]
    batch_size: int = 20
    cross_transfer_aria2_connections: int = 64
    cross_transfer_aria2_disk_cache: str = '32M'
    cross_transfer_aria2_enabled: bool = False
    cross_transfer_aria2_max_concurrent: int = 2
    cross_transfer_aria2_min_split_size: str = '1M'
    cross_transfer_backpressure_threshold: int = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_backpressure_threshold"]["default"]
    cross_transfer_daily_upload_limit_gb: int = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_daily_upload_limit_gb"]["default"]
    cross_transfer_direct_stream: bool = True
    cross_transfer_download_path: str = '/downloads'
    cross_transfer_download_threads: int = 16
    cross_transfer_enabled: bool = False
    cross_transfer_max_concurrent: int = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_max_concurrent"]["default"]
    cross_transfer_media_types: List[Any] = field(default_factory=lambda: ['movie', 'tv'])
    cross_transfer_rapid_miss_action: str = 'abort'
    cross_transfer_real_name_retention_hours: int = 24
    cross_transfer_residue_cleanup: bool = True
    cross_transfer_upload_breaker_cooldown_seconds: int = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_breaker_cooldown_seconds"]["default"]
    cross_transfer_upload_breaker_threshold: int = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_breaker_threshold"]["default"]
    cross_transfer_upload_concurrency: int = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_concurrency"]["default"]
    cross_transfer_upload_partsize_mb: int = CONCURRENCY_AND_COOLDOWN_PARAMS["cross_transfer_upload_partsize_mb"]["default"]
    cross_transfer_upload_proxy: str = ''
    cross_transfer_upload_proxy_password: str = ''
    cross_transfer_upload_proxy_username: str = ''
    download_non115_to_local: bool = True
    gopeed_connections: int = 0
    gopeed_download_path: str = '/app/Downloads'
    gopeed_enabled: bool = False
    gopeed_max_concurrent_tasks: int = 5
    gopeed_residue_cleanup: bool = True
    gopeed_token: str = field(default='', repr=False)
    gopeed_url: str = 'http://gopeed:9999'
    share_direct_to_staging: bool = True
    subscription_concurrency: int = CONCURRENCY_AND_COOLDOWN_PARAMS["subscription_concurrency"]["default"]
    transfer_risk_cooldown: int = CONCURRENCY_AND_COOLDOWN_PARAMS["transfer_risk_cooldown"]["default"]
    transfer_task_batch_size: int = CONCURRENCY_AND_COOLDOWN_PARAMS["transfer_task_batch_size"]["default"]
    upload_429_backoff_base_delay: float = DRIVER_429_AND_RATE_LIMIT_DEFAULTS["upload_429_backoff_base_delay"]
    upload_429_backoff_factor: float = DRIVER_429_AND_RATE_LIMIT_DEFAULTS["upload_429_backoff_factor"]
    upload_429_backoff_max_delay: float = DRIVER_429_AND_RATE_LIMIT_DEFAULTS["upload_429_backoff_max_delay"]
    upload_engine: str = 'auto'
    upload_rate_limit: int = DRIVER_429_AND_RATE_LIMIT_DEFAULTS["upload_rate_limit"]
    upload_resume_enabled: bool = True
    upload_verify_enabled: bool = True
    upload_verify_retries: int = 2

    # --- 整理 ---
    cross_season_path_guard: bool = True
    episode_dedup_enabled: bool = True
    local_resource_path: str = ''
    media_exists_guard_enabled: bool = True
    organize_after_upload: bool = False
    organize_batch_size: int = 100
    organize_conflict_policy: str = 'skip'
    organize_enabled: bool = True
    organize_generate_strm: bool = True
    organize_include_subtitles: bool = True
    organize_increment_enabled: bool = True
    organize_max_depth: int = 8
    organize_max_dirs: int = 1000
    organize_max_files: int = 500
    organize_max_groups: int = 500
    organize_quarantine_dir: str = '_未识别'
    organize_schedule_auto_execute: bool = True
    organize_schedule_cron: str = '0 4 * * *'
    organize_schedule_enabled: bool = False
    organize_schedule_interval_hours: int = 24
    organize_schedule_notify: bool = True
    organize_staging_cleanup: bool = True
    organize_staging_path: str = ''
    organize_subtitles: bool = True
    period_episode_rules: str = ''
    prefer_template_named_version: bool = True
    quality_min_gain_mb: int = 200
    quality_min_gain_percent: int = 10
    skip_other_season_dirs: bool = True
    subtitle_extensions: List[Any] = field(default_factory=lambda: ['.srt', '.ass', '.ssa', '.vtt', '.sub', '.sup', '.idx', '.smi', '.mks'])
    subtitle_traditional_to_simplified: bool = False
    type_folder_enabled: bool = False
    type_folder_movie: str = '电影'
    type_folder_tv: str = '剧集'
    upgrade_episode_limit: int = 0
    upgrade_mode: str = 'largest'
    upgrade_subscribe_ids: List[Any] = field(default_factory=lambda: [])
    verify_landed_enabled: bool = True

    # --- STRM ---
    strm_base_url: str = ''
    strm_full_scan_budget: int = 900
    strm_full_scan_cleanup_delete_empty_dirs: bool = False
    strm_full_scan_cleanup_delete_nfo: bool = False
    strm_full_scan_cleanup_orphans: bool = False
    strm_full_scan_enabled: bool = False
    strm_full_scan_overwrite: bool = False
    strm_full_scan_overwrite_mode: str = 'smart'
    strm_full_sync_cleanup_confirm_mode: str = 'none'
    strm_full_sync_paths: List[Any] = field(default_factory=lambda: ['/strm/115网盘/电影#/Alist/影视/moviepilot/媒体库/电影', '/strm/115网盘/剧集#/Alist/影视/moviepilot/媒体库/剧集'])
    strm_full_sync_remove_unless_dir: bool = True
    strm_full_sync_remove_unless_file: bool = False
    strm_full_sync_remove_unless_max_threshold: int = 10
    strm_full_sync_remove_unless_stable_threshold: int = 5
    strm_full_sync_remove_unless_strm: bool = True
    strm_generate_blacklist: List[Any] = field(default_factory=lambda: [])
    strm_generate_enabled: bool = True
    strm_increment_budget: int = 180
    strm_increment_enabled: bool = True
    strm_increment_minutes: int = 10
    strm_increment_sync_paths: List[Any] = field(default_factory=lambda: ['/strm/115网盘/电影#/Alist/影视/moviepilot/媒体库/电影', '/strm/115网盘/剧集#/Alist/影视/moviepilot/媒体库/剧集'])
    strm_increment_sync_remove_unless_dir: bool = False
    strm_increment_sync_remove_unless_file: bool = False
    strm_increment_sync_remove_unless_max_threshold: int = 10
    strm_increment_sync_remove_unless_stable_threshold: int = 5
    strm_increment_sync_remove_unless_strm: bool = False
    strm2_cleanup_confirm_mode: str = 'none'
    strm2_emby_mediainfo_enabled: bool = True
    strm2_enabled: bool = True
    strm2_full_batch_num: int = 200
    strm2_full_cron: str = '0 4 * * *'
    strm2_increment_cron: str = ''
    strm2_increment_enabled: bool = True
    strm2_media_server_refresh_delay: int = 0
    strm2_media_server_refresh_enabled: bool = True
    strm2_mirror_root: str = '/strm/115网盘'
    strm2_min_file_size: int = 0
    strm2_overwrite_mode: str = 'smart'
    strm2_pan_media_root: str = ''
    strm2_remove_unless_dir: bool = False
    strm2_remove_unless_file: bool = False
    strm2_remove_unless_max_threshold: int = 20
    strm2_remove_unless_stable_threshold: int = 3
    strm2_remove_unless_strm: bool = False
    strm2_writer_buffer: int = 64
    strm_url_template: str = '{base_url}/api/v1/plugin/CloudSubscribeX/redirect?pickcode={pickcode}&file_name={file_name}'

    # --- TG 频道 ---
    tg_api_hash: str = ''
    tg_api_id: int = 0
    tg_channel_rules: List[Any] = field(default_factory=lambda: [])
    tg_channels: str = ''
    tg_monitor_enabled: bool = False
    tg_monitor_exclude_keywords: str = ''
    tg_monitor_interval_minutes: int = 10
    tg_monitor_keywords: str = ''
    tg_monitor_max_items: int = 500
    tg_monitor_scan_limit: int = 20
    tg_quality_codec_order: str = 'HEVC,AVC,AV1'
    tg_quality_hdr_order: str = 'DOLBY VISION,HDR10+,HDR10,HDR,SDR'
    tg_quality_preference_enabled: bool = True
    tg_quality_preferred_groups: str = ''
    tg_quality_resolution_order: str = '4K,1080P,720P'
    tg_session: str = ''

    # --- Emby 与媒体服务器 ---
    emby_mediainfo_enabled: bool = False
    emby_proxy_allowed_clients: str = ''
    emby_proxy_enabled: bool = False
    emby_proxy_port: int = 3010
    emby_proxy_upstream: str = ''
    media_server_ignore_paths: str = ''
    media_server_path_mappings: str = ''
    media_server_refresh_delay: int = 0
    media_server_refresh_enabled: bool = True
    media_servers: List[Any] = field(default_factory=lambda: [])

    # --- 通知 ---
    notification_type: str = 'Plugin'
    notify: bool = True
    notify_template_checkin: str = DEFAULT_TEMPLATES["notify_template_checkin"]
    notify_template_delete: str = DEFAULT_TEMPLATES["notify_template_delete"]
    notify_template_upgrade: str = DEFAULT_TEMPLATES["notify_template_upgrade"]
    webhook_enabled: bool = False
    webhook_method: str = 'POST'
    webhook_timeout: int = 10
    webhook_url: str = ''

    # --- 签到 ---
    checkin_auto_retry: bool = _EXTRA_DEFAULTS["checkin_auto_retry"]
    checkin_cron: str = _EXTRA_DEFAULTS["checkin_cron"]
    checkin_retry_count: int = _EXTRA_DEFAULTS["checkin_retry_count"]
    dian115_email: str = _EXTRA_DEFAULTS["dian115_email"]
    dian115_lottery_count: int = 1
    dian115_lottery_enabled: bool = False
    dian115_password: str = _EXTRA_DEFAULTS["dian115_password"]
    juying_password: str = _EXTRA_DEFAULTS["juying_password"]
    juying_username: str = _EXTRA_DEFAULTS["juying_username"]
    pinglian_password: str = _EXTRA_DEFAULTS["pinglian_password"]
    pinglian_username: str = _EXTRA_DEFAULTS["pinglian_username"]
    woniu_password: str = _EXTRA_DEFAULTS["woniu_password"]
    woniu_username: str = _EXTRA_DEFAULTS["woniu_username"]

    # --- 网盘凭证 ---
    alipan_access_token: str = _EXTRA_DEFAULTS["alipan_access_token"]
    alipan_refresh_token: str = _EXTRA_DEFAULTS["alipan_refresh_token"]
    alipan_request_timeout: int = _EXTRA_DEFAULTS["alipan_request_timeout"]
    cloud_drive: str = '115'
    guangya_access_token: str = _EXTRA_DEFAULTS["guangya_access_token"]
    guangya_client_id: str = _EXTRA_DEFAULTS["guangya_client_id"]
    guangya_device_id: str = _EXTRA_DEFAULTS["guangya_device_id"]
    guangya_refresh_token: str = _EXTRA_DEFAULTS["guangya_refresh_token"]
    guangya_request_timeout: int = _EXTRA_DEFAULTS["guangya_request_timeout"]
    hdhaven_password: str = _EXTRA_DEFAULTS["hdhaven_password"]
    hdhaven_username: str = _EXTRA_DEFAULTS["hdhaven_username"]
    p123_request_timeout: int = _EXTRA_DEFAULTS["p123_request_timeout"]
    p123_token: str = _EXTRA_DEFAULTS["p123_token"]
    quark_checkin_url: str = _EXTRA_DEFAULTS["quark_checkin_url"]
    quark_cookie: str = _EXTRA_DEFAULTS["quark_cookie"]
    quark_request_timeout: int = _EXTRA_DEFAULTS["quark_request_timeout"]
    tianyi_access_token: str = _EXTRA_DEFAULTS["tianyi_access_token"]
    tianyi_cookie: str = _EXTRA_DEFAULTS["tianyi_cookie"]
    tianyi_refresh_token: str = _EXTRA_DEFAULTS["tianyi_refresh_token"]
    tianyi_request_timeout: int = _EXTRA_DEFAULTS["tianyi_request_timeout"]
    tianyi_session_key: str = _EXTRA_DEFAULTS["tianyi_session_key"]
    yun139_authorization: str = _EXTRA_DEFAULTS["yun139_authorization"]
    yun139_request_timeout: int = _EXTRA_DEFAULTS["yun139_request_timeout"]

    # --- 其他 ---
    agent_enabled: bool = True
    block_end_time: str = '23:59'
    block_start_time: str = '18:00'
    block_system_subscribe: bool = False
    cron: str = '30 2,10,18 * * *'
    enable_cloud_upgrade: bool = False
    enable_pt_upgrade: bool = False
    enabled: bool = False
    exclude_keywords: List[Any] = field(default_factory=lambda: [])
    image_scrape_enabled: bool = False
    log_level: str = 'INFO'
    mp_base_url: str = 'http://127.0.0.1:3000'
    mp_organize_after_share_save: bool = True
    nfo_scrape_enabled: bool = False
    offline_timeout: int = 30
    platform_deep_delete_enabled: bool = False
    platform_deep_delete_title_keywords: List[Any] = field(default_factory=lambda: ['深度删除', '神医'])
    platform_download_policy: str = 'block'
    platform_download_strategy: str = 'prefer_115'
    platform_media_sync_enabled: bool = False
    self_heal_interval: int = 10
    share_strm_cleanup_cron: str = '0 5 * * 0'
    share_strm_cleanup_delete_empty_dirs: bool = False
    share_strm_cleanup_delete_mode: str = 'confirm'
    share_strm_cleanup_delete_nfo: bool = False
    share_strm_cleanup_delete_organize_records: bool = False
    share_strm_cleanup_enabled: bool = False
    share_strm_cleanup_paths: List[Any] = field(default_factory=lambda: [])
    share_strm_cleanup_register_missing_media: bool = False
    share_strm_configs: List[Any] = field(default_factory=lambda: [])
    share_strm_min_file_size: int = 0
    share_strm_organize_after_generate: bool = False
    share_strm_sync_cron: str = '0 6 * * *'
    share_strm_sync_enabled: bool = False
    show_sidebar_nav: bool = True
    storage_module: str = 'plus'
    timeout_default_connect: int = 30
    timeout_default_pool: int = 15
    timeout_default_read: int = 60
    timeout_default_write: int = 60
    timeout_enabled: bool = True
    timeout_slow_connect: int = 30
    timeout_slow_pool: int = 15
    timeout_slow_read: int = 300
    timeout_slow_write: int = 300
    video_extensions: List[Any] = field(default_factory=lambda: ['.mkv', '.mp4', '.avi', '.iso'])

    # normalize 后用户配置里实际在场的键（用于“缺省保旧值”语义）。
    present: FrozenSet[str] = frozenset()

    @classmethod
    def from_config(cls, raw: Dict[str, Any] | None) -> "PluginSettings":
        """启动时解析一次：声明默认值 + normalize 后的用户配置。

        不做值 coercion（bool/int/clamp 仍在 _apply_* 里，保持行为一字不差）。
        未知键丢弃；present 记录 normalize 后用户实际在场的键。
        """
        normalized = normalize_plugin_config(dict(raw or {}))
        merged: Dict[str, Any] = UIConfig.get_default_config()
        merged.update(_EXTRA_DEFAULTS)
        merged.update(normalized)
        field_names = {f.name for f in _dc_fields(cls)} - {"present"}
        kwargs = {
            f.name: copy.deepcopy(merged[f.name])
            for f in _dc_fields(cls)
            if f.name != "present" and f.name in merged
        }
        kwargs["present"] = frozenset(k for k in normalized if k in field_names)
        return cls(**kwargs)

    def to_dict(self) -> Dict[str, Any]:
        """回兼容：展开成普通配置 dict（仅 Settings 字段）。"""
        return {
            f.name: getattr(self, f.name)
            for f in _dc_fields(self)
            if f.name != "present"
        }
