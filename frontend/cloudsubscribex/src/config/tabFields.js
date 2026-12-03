// #46 §6：七页签的字段排布。
//
// 与 fields.js 的 TASK_LAYOUT（设置弹窗 6 组）并列的第二种呈现：同样
// 只按 key 从同一批 legacy 定义里挑字段重组，不复制定义、不新增字段。
// 因此七页签字段并集 + 下面的 TAB_CONFIG_ONLY_KEYS = 240 项静态，
// 与 tests/test_config_regroup_1_29_5.py 的 TASK_COUNTS 同一基数。
//
// 分组口径（csx-seven-modules.md）：
// - 搜索：search 通用设置 + 后端动态搜索渠道 schema；
// - 订阅：追更（basic 11 + subscribe + subsources）+ 洗版 upgrade +
//   订阅范围 + 整理队列里的漏斗键（funnel_*，订阅进漏斗）；
// - 下载：transfer 剩余的转存控制/媒体识别/aria2/上传键 + 跨盘缓存目录；
// - 整理：organize.js 全部 8 键 + transfer.js 前部整理开关
//   （mp_organize_after_share_save / organize_subtitles /
//   subtitle_traditional_to_simplified / organize_after_upload /
//   organize_staging_path / organize_staging_cleanup）；
// - STRM：旧播放组 18 键（strm + emby + media_servers + 入库通知 4 键）
//   + 媒体库通知 5 键 + 本地媒体根路径/刮削 3 键；
// - 网盘驱动：旧网盘组 basic 7 键 + cloud_drive 目标盘键 + 后端动态
//   驱动 schema（DriverRegistry.get_driver_schemas()，只换挂载点）；
// - 渠道管理：tg 11 键 + 签到 checkin 4 键（签到属于渠道管理）。
//
// TAB_CONFIG_ONLY_KEYS：通知与 Webhook 9 键不进任何页签，按 #46 任务书
// 留在设置页（通知不单独成页，模板类配置留在设置里）；
// notify_template_* 三字段按既有约定保留，不删。

import {assembleTaskSection, createLegacySections} from "./fields.js";

// basic 里属于追更的 11 键（与 TASK_LAYOUT tracking 组同一列表）。
const TRACKING_BASIC_KEYS = [
  "cron",
  "takeover_new_subscribes",
  "block_system_subscribe",
  "block_start_time",
  "block_end_time",
  "platform_download_policy",
  "platform_transfer_history_enabled",
  "title_subscribe_enabled",
  "subscribe_all_missing_seasons",
  "subscribe_skip_season_zero",
  "subscribe_season_limit",
];

// transfer 里属于下载的键（转存控制去掉整理开关 + 媒体识别 + 跨盘缓存目录）。
const DOWNLOAD_TRANSFER_KEYS = [
  "cross_transfer_enabled",
  "skip_other_season_dirs",
  "cross_season_path_guard",
  "media_exists_guard_enabled",
  "anime_pack_preferred",
  "offline_timeout",
  "cross_transfer_info",
  "transfer_task_batch_size",
  "subscription_concurrency",
  "transfer_risk_cooldown",
  "batch_size",
  "batch_interval",
  "cross_transfer_direct_stream",
  "cross_transfer_rapid_miss_action",
  "cross_transfer_upload_proxy",
  "cross_transfer_upload_proxy_username",
  "cross_transfer_upload_proxy_password",
  "cross_transfer_daily_upload_limit_gb",
  "cross_transfer_download_threads",
  "cross_transfer_upload_concurrency",
  "cross_transfer_upload_partsize_mb",
  "cross_transfer_upload_breaker_threshold",
  "cross_transfer_upload_breaker_cooldown_seconds",
  "cross_transfer_max_concurrent",
  "cross_transfer_aria2_enabled",
  "cross_transfer_aria2_connections",
  "cross_transfer_aria2_max_concurrent",
  "cross_transfer_aria2_min_split_size",
  "cross_transfer_aria2_disk_cache",
  "cross_transfer_media_types",
  "cross_transfer_residue_cleanup",
  "cross_transfer_real_name_retention_hours",
  "cross_transfer_cleanup_residue",
  "video_extensions",
  "subtitle_extensions",
  "type_folder_enabled",
  "type_folder_movie",
  "type_folder_tv",
  "type_folder_info",
];

// transfer 里属于整理的键。
const ORGANIZE_TRANSFER_KEYS = [
  "mp_organize_after_share_save",
  "organize_subtitles",
  "subtitle_traditional_to_simplified",
  "organize_after_upload",
  "organize_staging_path",
  "organize_staging_cleanup",
];

// transfer 里属于订阅的键：订阅范围 3 键 + 漏斗 11 键。
const SUBSCRIBE_TRANSFER_KEYS = [
  "subscribe_filter_mode",
  "exclude_subscribes",
  "include_subscribes",
  "funnel_enabled",
  "funnel_recent_done_window_hours",
  "funnel_phase1_enabled",
  "funnel_phase2_enabled",
  "funnel_phase3_enabled",
  "funnel_target_dir",
  "funnel_trigger",
  "funnel_inflight_lease_seconds",
  "funnel_max_attempts",
  "funnel_dedup_strict",
  "funnel_scan_dry_run",
];

// notify 里属于 STRM 的键：入库通知 4 键在 playback 组里已含 media_server_*，
// 这里只列媒体库通知 5 键；入库通知 4 键见 STRM_TAB_NOTIFY_KEYS。
const STRM_NOTIFY_KEYS = [
  "platform_media_sync_enabled",
  "platform_deep_delete_enabled",
  "platform_deep_delete_title_keywords",
  "media_library_webhook_urls",
  "media_library_webhook_help",
];

// notify 里属于 STRM 的入库通知 4 键（旧 playback 组出处）。
const STRM_PLAYBACK_NOTIFY_KEYS = [
  "media_server_refresh_enabled",
  "emby_mediainfo_enabled",
  "media_server_refresh_delay",
  "media_server_path_mappings",
];

// transfer 里属于 STRM 的键：本地媒体根路径 + 刮削。
const STRM_TRANSFER_KEYS = [
  "local_resource_path",
  "nfo_scrape_enabled",
  "image_scrape_enabled",
];

// 网盘驱动页的 basic 键：旧网盘组 7 键 + cloud_drive 目标盘键。
const DRIVE_BASIC_KEYS = [
  "enabled",
  "show_sidebar_nav",
  "agent_enabled",
  "direct_transfer_enabled",
  "mp_base_url",
  "period_episode_rules",
  "media_server_ignore_paths",
  "cloud_drive",
];

// 不进任何页签、只留在设置页的键（通知与 Webhook）。
export const TAB_CONFIG_ONLY_KEYS = [
  "notify",
  "notification_type",
  "notify_template_upgrade",
  "notify_template_checkin",
  "notify_template_delete",
  "webhook_enabled",
  "webhook_url",
  "webhook_method",
  "webhook_timeout",
];

export const TAB_LAYOUT = [
  {
    value: "search",
    title: "网盘搜索",
    icon: "mdi-magnify",
    sources: [{from: "search"}],
    subtabsFrom: "search",
  },
  {
    value: "subscribe",
    title: "订阅管理",
    icon: "mdi-format-list-checks",
    sources: [
      {from: "basic", keys: TRACKING_BASIC_KEYS},
      {from: "subscribe"},
      {from: "subsources"},
      {from: "upgrade"},
      {from: "transfer", keys: SUBSCRIBE_TRANSFER_KEYS, groupTitle: "订阅与漏斗"},
    ],
    subtabsFrom: "subsources",
  },
  {
    value: "download",
    title: "下载管理",
    icon: "mdi-cloud-download-outline",
    sources: [
      {from: "transfer", keys: DOWNLOAD_TRANSFER_KEYS},
      {
        from: "transfer",
        keys: ["cross_transfer_download_path"],
        groupTitle: "本地缓存",
      },
    ],
  },
  {
    value: "organize",
    title: "网盘整理",
    icon: "mdi-folder-move-outline",
    sources: [
      {from: "organize"},
      {
        from: "transfer",
        keys: ORGANIZE_TRANSFER_KEYS,
        groupTitle: "整理开关",
        // 3.7.9：外面只留 6 项常用开关，补一句话说明（“转存控制”组
        // 本身无 hint，assembleTaskSection 不会替它带过来）。
        groupHint: "直存与上传后交给谁整理，附带字幕与暂存目录处理",
      },
    ],
  },
  {
    value: "strm",
    title: "STRM生成",
    icon: "mdi-file-video-outline",
    sources: [
      {from: "strm"},
      {from: "emby"},
      {from: "basic", keys: ["media_servers"], groupTitle: "媒体库"},
      {from: "notify", keys: [...STRM_PLAYBACK_NOTIFY_KEYS, ...STRM_NOTIFY_KEYS]},
      {from: "transfer", keys: STRM_TRANSFER_KEYS, groupTitle: "本地媒体与刮削"},
    ],
  },
  {
    value: "drive",
    title: "网盘驱动",
    icon: "mdi-cloud-cog-outline",
    sources: [
      {from: "basic", keys: DRIVE_BASIC_KEYS},
      {from: "drive"},
    ],
    subtabsFrom: "drive",
  },
  {
    value: "channels",
    title: "渠道管理",
    icon: "mdi-hub-outline",
    sources: [{from: "tg"}, {from: "checkin"}],
  },
];

export function createTabSections(options, config = {}) {
  const legacy = createLegacySections(options, config);
  return TAB_LAYOUT.map((tab) => assembleTaskSection(tab, legacy));
}
