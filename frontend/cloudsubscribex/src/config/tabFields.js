// #46 §6：七页签的字段排布。
//
// 与 fields.js 的 TASK_LAYOUT（设置弹窗 6 组）并列的第二种呈现：同样
// 只按 key 从同一批 legacy 定义里挑字段重组，不复制定义、不新增字段。
// 因此七页签字段并集 + 下面的 TAB_CONFIG_ONLY_KEYS = 259 项静态
//（页签去重 242 + 设置独占 17），与 tests/test_config_regroup_1_29_5.py
// 的 TASK_COUNTS 同一基数（263 总数 − 4 跨组复用键）。
// Gopeed 第 1 步（2026-12-08）：+gopeed_enabled，258→259 / 独占 16→17。
//
// 分组口径（csx-seven-modules.md）：
// - 搜索：search 通用设置 + 后端动态搜索渠道 schema；
// - 订阅：原型订阅管理页（订阅接管 / 接管设置 / 订阅行为 / 订阅范围 /
//   选源与跳过 / 提供方）+ 榜单自动订阅页（榜单自动订阅 / 运行设置 /
//   代理服务器 / 各源可折叠详情组）；洗版已移回渠道管理页签（P1-14）。
// - 下载：原型扁平 6 组——下载与直存 / 链接直达转存 / 下载支持的网盘
//   （DownloadTransferPage.vue 手写）+ 转存控制 / 本地路径与 STRM /
//   转存目录（本表，见 TAB_LAYOUT download 项）；转存结果写入整理历史
//   （basic 键）放转存控制组首；本地路径与 STRM 含跨盘缓存目录、
//   本地媒体根路径/刮削与目录结构 4 键（媒体扩展名 2 键已移回基础页）；
//   转存目录 2 键（organize_staging_path 相关）同时在整理页出现。
// - 整理：organize.js 全部 8 键 + transfer.js 前部整理开关
//   （mp_organize_after_share_save / organize_subtitles /
//   subtitle_traditional_to_simplified / organize_after_upload /
//   organize_staging_path / organize_staging_cleanup）；
// - STRM：旧播放组 18 键（strm + emby + media_servers + 入库通知 4 键）
//   + 媒体库通知 5 键 + 本地媒体根路径/刮削 3 键；
//   3.8.6：emby 启用开关单拆“Emby反代”组，媒体信息字段收进“媒体信息”组；
// - 网盘驱动：运行设置 5 键 + drive 动态 schema 拆出的 115账号 /
//   上传引擎 / 上传调参 / 熔断与退避 / 上传代理 / 请求超时；
//   提供方 3 键已搬到订阅管理页（原型订阅管理页“提供方”组）；
// - 渠道管理：tg 11 键（频道监控开关单拆一组）+ 签到 checkin 4 键（签到属于渠道管理）
//   + 洗版 upgrade（网盘洗版开关单拆一组，其余 4 组原样跟后）。
//
// TAB_CONFIG_ONLY_KEYS：通知与 Webhook 9 键不进任何页签，按 #46 任务书
// 留在设置页（通知不单独成页，模板类配置留在设置里）；
// notify_template_* 三字段按既有约定保留，不删。

import {
  assembleTaskSection,
  createLegacySections,
  DRIVE_ACCOUNT_KEYS,
  DRIVE_BREAKER_KEYS,
  DRIVE_ENGINE_KEYS,
  DRIVE_PICKED_KEYS,
  DRIVE_PROXY_KEYS,
  DRIVE_TIMEOUT_KEYS,
  DRIVE_TUNING_KEYS,
} from "./fields.js";

// transfer 里属于下载的键：转存控制组（去掉整理开关 6 键、订阅范围 3 键、
// 选源与跳过 4 键与媒体识别/目录结构键，见下面三组）。
// 3.9.2：原 DOWNLOAD_TRANSFER_KEYS 里的 8 个上传键（代理三项、每日上限、
// 上传并发/分片、熔断两项）定义在 drive/static.js，从 "transfer" 取不到，
// 在下载页签从未渲染过（node 实测 29 键里没有它们），归属仍是驱动页，
// 拆组时不再列出。
const DOWNLOAD_TRANSFER_CONTROL_KEYS = [
  "cross_transfer_enabled",
  "offline_timeout",
  "cross_transfer_info",
  "transfer_task_batch_size",
  "subscription_concurrency",
  "transfer_risk_cooldown",
  "batch_size",
  "batch_interval",
  "cross_transfer_direct_stream",
  "cross_transfer_rapid_miss_action",
  "cross_transfer_download_threads",
  "cross_transfer_max_concurrent",
  "cross_transfer_aria2_enabled",
  "gopeed_enabled",
  "gopeed_url",
  "gopeed_token",
  "gopeed_connections",
  "gopeed_max_concurrent_tasks",
  "gopeed_residue_cleanup",
  "gopeed_download_path",
  "cross_transfer_aria2_connections",
  "cross_transfer_aria2_max_concurrent",
  "cross_transfer_aria2_min_split_size",
  "cross_transfer_aria2_disk_cache",
  "cross_transfer_media_types",
  "cross_transfer_residue_cleanup",
  "cross_transfer_real_name_retention_hours",
  "cross_transfer_cleanup_residue",
];

// 3.9.2：原“媒体库目录结构”组 4 键，按原型归入“本地路径与 STRM”
//（type_folder_info 明写影响本地 STRM 目录层级）。
const DOWNLOAD_TYPE_FOLDER_KEYS = [
  "type_folder_enabled",
  "type_folder_movie",
  "type_folder_tv",
  "type_folder_info",
];

// 3.9.2：原型“转存目录”组字段——转存目录本体 + 清理该目录的开关。
// organize_after_upload 是整理流程开关，仍只留在整理页“整理开关”组。
const DOWNLOAD_STAGING_KEYS = ["organize_staging_path", "organize_staging_cleanup"];

// transfer 里属于整理的键。
const ORGANIZE_TRANSFER_KEYS = [
  "mp_organize_after_share_save",
  "organize_subtitles",
  "subtitle_traditional_to_simplified",
  "organize_after_upload",
  "organize_staging_path",
  "organize_staging_cleanup",
];

// transfer 里属于订阅的键：订阅范围 3 键（3.8.0：漏斗 11 键已删）。
const SUBSCRIBE_TRANSFER_KEYS = ["subscribe_filter_mode", "exclude_subscribes", "include_subscribes"];

// 3.8.6：原型订阅管理页“选源与跳过”组的 4 键（原在下载页转存控制组）。
const SUBSCRIBE_SOURCE_SKIP_KEYS = [
  "anime_pack_preferred",
  "skip_other_season_dirs",
  "cross_season_path_guard",
  "media_exists_guard_enabled",
];

// 3.8.6：原型订阅管理页“提供方”组的 3 键（原在驱动页提供方设置组）。
// media_servers 不搬：它是媒体服务器多选，留在 STRM 页媒体库组。
const SUBSCRIBE_PROVIDER_KEYS = ["cloud_drive", "period_episode_rules", "media_server_ignore_paths"];

// 3.8.6：原型下载页转存控制组首项“转存结果写入 MP 整理历史”
//（basic 键，原在订阅页运行设置组里）。
const DOWNLOAD_HISTORY_KEY = ["platform_transfer_history_enabled"];

// transfer 里属于 STRM 的键：本地媒体根路径 + 刮削。
const STRM_TRANSFER_KEYS = [
  "local_resource_path",
  "nfo_scrape_enabled",
  "image_scrape_enabled",
];

// 网盘驱动页的 basic 键：运行设置 4 键（3.8.6：提供方 3 键搬到订阅管理页
// “提供方”组，见 SUBSCRIBE_PROVIDER_KEYS；mp_base_url 搬到订阅管理页
// “接管设置”组（原型接管设置含 MoviePilot 内部地址），不在两页重复出现；
// media_servers 留在 STRM 页）。
const DRIVE_BASIC_KEYS = [
  "enabled",
  "show_sidebar_nav",
  "agent_enabled",
  "direct_transfer_enabled",
];

// 3.9.1：原型网盘驱动页上传分组的键位见 fields.js（DRIVE_*_KEYS，
// 页签与设置弹窗网盘管理共用同一份键表，不两处手抄）。

// 不进任何页签、只留在设置页的键：通知与 Webhook 9 键 +
// 3.9.7 P1 新增/移入设置页的 7 键——系统配置新增 5 键
//（storage_module / log_level / doctor_run / diagnostic_export /
// drive_test，无对应页签）+ 媒体扩展名 2 键（P1-13 移回基础页，
// 不再属于下载页签）。
// Gopeed 第 1 步（2026-12-08）：+gopeed_enabled（转存开关只在设置弹窗，不进页签）。
// Gopeed 地址/令牌（2026-12-09）：+gopeed_url、+gopeed_token，同进设置弹窗，不进页签——
// 地址与令牌没有默认值可写死，开关单开时令牌为空则 Gopeed 根本不启用。
// Gopeed 进下载页签（2026-12-09）：三键同时进下载页签的转存控制组
// （DOWNLOAD_TRANSFER_CONTROL_KEYS），不再是“只留设置页”——用户按
// 订阅同步 > 下载转存找 Gopeed 时，设置弹窗里才有是不够的。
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
  "storage_module",
  "log_level",
  "doctor_run",
  "diagnostic_export",
  "drive_test",
  "video_extensions",
  "subtitle_extensions",
];

export const TAB_LAYOUT = [
  {
    value: "search",
    title: "网盘搜索",
    icon: "mdi-magnify",
    sources: [{from: "search"}],
    // 3.8.6：subtabsFrom 保留——SearchChannelsPage 用 section.subtabs
    // 建 15 源列表、用 section.groups（group.tab）建各源配置；
    // 只改渲染（SearchTab 不再走 ConfigSection 的横向 tab 条），不删数据。
    subtabsFrom: "search",
  },
  {
    value: "subscribe",
    title: "订阅管理",
    icon: "mdi-format-list-checks",
    // 3.8.6：原型订阅管理页顺序——订阅接管 / 接管设置 / 订阅行为 /
    // 订阅范围 / 选源与跳过 / 提供方，再接榜单自动订阅页
    // （榜单自动订阅 / 运行设置 / 代理服务器 / 各源可折叠详情组）。
    // 洗版组已移回渠道管理页签（3.9.7 P1-14），不再收进订阅管理。
    // subtabsFrom 已删：榜单源不再走 ConfigSection 横向 tab 条，
    // 各源组直接以可折叠分组扁平列出（与原型同形）。
    sources: [
      {from: "basic", keys: ["takeover_new_subscribes"], groupTitle: "订阅接管"},
      {
        from: "basic",
        keys: ["block_system_subscribe", "platform_download_policy", "platform_download_strategy", "block_start_time", "block_end_time"],
        groupTitle: "接管设置",
      },
      {
        from: "basic",
        keys: ["cron", "mp_base_url"],
        groupTitle: "接管设置",
      },
      {
        from: "basic",
        keys: [
          "title_subscribe_enabled",
          "subscribe_all_missing_seasons",
          "subscribe_skip_season_zero",
          "subscribe_season_limit",
        ],
        groupTitle: "订阅行为",
      },
      {from: "transfer", keys: SUBSCRIBE_TRANSFER_KEYS, groupTitle: "订阅范围"},
      {from: "transfer", keys: SUBSCRIBE_SOURCE_SKIP_KEYS, groupTitle: "选源与跳过"},
      {from: "basic", keys: SUBSCRIBE_PROVIDER_KEYS, groupTitle: "提供方"},
      // 3.9.7 P1-16：榜单恢复独立组（只有启用开关，原型榜单页第一组），
      // 其余运行设置字段原样跟在后面。
      {from: "subscribe", keys: ["auto_subscribe_enabled"], groupTitle: "榜单自动订阅"},
      {from: "subscribe", exclude: ["auto_subscribe_enabled"]},
      {from: "subsources"},
      // 3.9.7 P1-14：洗版移回其他功能（渠道管理页签），不再收进订阅管理。
    ],
  },
  {
    value: "download",
    title: "下载管理",
    icon: "mdi-cloud-download-outline",
    // 3.9.4：原型下载转存页扁平 6 组——下载与直存 / 链接直达转存 /
    // 下载支持的网盘在 DownloadTransferPage.vue 手写，后 3 组（本表）
    // 由它内层的 ConfigSection 按本页签渲染，6 组同处一个根容器；
    // 顺序即原型顺序：转存控制 / 本地路径与 STRM / 转存目录。
    // 原“媒体与字幕识别 / 媒体库目录结构 / 本地缓存”3 组拆进后两组。
    sources: [
      // 3.8.6：转存结果写入整理历史放组首（原型下载页转存控制组首项）。
      // cross_transfer_enabled 在定义顺序里本就排在它后面（总开关，
      // 门控下面多数字段的 show 条件，不可挪出本组）。
      {from: "basic", keys: DOWNLOAD_HISTORY_KEY, groupTitle: "转存控制"},
      {from: "transfer", keys: DOWNLOAD_TRANSFER_CONTROL_KEYS, groupTitle: "转存控制"},
      // 原型“本地路径与 STRM”组顺序：本地下载目录 / 本地媒体根路径 /
      // 刮削生成 NFO / 图片；目录结构 4 键跟在后面。
      {from: "transfer", keys: ["cross_transfer_download_path"], groupTitle: "本地路径与 STRM"},
      {from: "transfer", keys: STRM_TRANSFER_KEYS, groupTitle: "本地路径与 STRM"},
      // 3.9.7 P1-13：媒体扩展名（video/subtitle_extensions）移回基础页，
      // 不再属于下载页本地路径与 STRM 组（原型下载页无此两项）。
      {from: "transfer", keys: DOWNLOAD_TYPE_FOLDER_KEYS, groupTitle: "本地路径与 STRM"},
      // 原型“转存目录”组：转存目录字段 + 提示横幅（groupHint）。
      // 原型横幅原文 70 字、两句话，超静态说明 40 字/一句话的限，
      // 改写成一句 34 字浓缩版，两条路都保留（转存目录按目录对归入
      // 媒体库、本地下载走 MP 下载器监控整理链）。
      {
        from: "transfer",
        keys: DOWNLOAD_STAGING_KEYS,
        groupTitle: "转存目录",
        groupHint:
          "转存目录由网盘整理按目录对归入媒体库，本地下载走 MP 下载器监控整理链",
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
    // 3.8.6：按原型 STRM 生成 / Emby 反代两页拆组——Emby 反代启用开关
    // 单独成组，媒体信息字段从入库通知 / 媒体库通知收进“媒体信息”组；
    // 其余组（媒体库 / 入库通知 / 媒体库通知 / 本地媒体与刮削）原样保留。
    sources: [
      {from: "strm"},
      {from: "emby", keys: ["emby_proxy_enabled"], groupTitle: "Emby反代"},
      {
        from: "emby",
        keys: ["emby_proxy_port", "emby_proxy_upstream", "emby_proxy_allowed_clients"],
        groupTitle: "反代设置",
      },
      {from: "basic", keys: ["media_servers"], groupTitle: "媒体库"},
      {from: "notify", keys: ["media_server_refresh_enabled"], groupTitle: "入库通知"},
      {
        from: "notify",
        keys: [
          "emby_mediainfo_enabled",
          "media_server_refresh_delay",
          "media_server_path_mappings",
          "platform_deep_delete_enabled",
          "platform_deep_delete_title_keywords",
        ],
        groupTitle: "媒体信息",
      },
      {
        from: "notify",
        keys: ["platform_media_sync_enabled", "media_library_webhook_urls", "media_library_webhook_help"],
        groupTitle: "媒体库通知",
      },
      {from: "transfer", keys: STRM_TRANSFER_KEYS, groupTitle: "本地媒体与刮削"},
    ],
  },
  {
    value: "drive",
    title: "网盘驱动",
    icon: "mdi-cloud-cog-outline",
    // 3.8.6：按原型网盘驱动页拆组——115账号 / 上传引擎 / 上传调参 /
    // 熔断与退避 / 上传代理；subtabsFrom 已删，不再走 ConfigSection
    // 横向 tab 条；运行设置（插件总开关）与请求超时（后端真实字段，
    // 原型静态 mock 未画）保留并在报告中写明；其余 6 盘凭证只在
    // 下载转存页，不在这里重复；驱动测试无独立后端端点，由 DriveTab
    // 顶部的体检面板覆盖（体检含当前网盘登录校验）。
    sources: [
      {from: "basic", keys: DRIVE_BASIC_KEYS},
      {from: "drive", keys: DRIVE_ACCOUNT_KEYS},
      {from: "drive", keys: DRIVE_ENGINE_KEYS, groupTitle: "上传引擎"},
      {from: "drive", keys: DRIVE_TUNING_KEYS, groupTitle: "上传调参"},
      {from: "drive", keys: DRIVE_BREAKER_KEYS, groupTitle: "熔断与退避"},
      {from: "drive", keys: DRIVE_PROXY_KEYS, groupTitle: "上传代理"},
      {from: "drive", keys: DRIVE_TIMEOUT_KEYS},
      // 兜底：后端动态 schema 里本表未列的新字段仍进驱动页（用动态组
      // 自身标题，不丢字段、不重复——已拆分的键由 exclude 剔掉）。
      {from: "drive", exclude: DRIVE_PICKED_KEYS},
    ],
  },
  {
    value: "channels",
    title: "渠道管理",
    icon: "mdi-hub-outline",
    // 3.8.6：按原型渠道管理页拆组——频道监控启用开关单独成组，
    // 其余（TG账号 / 监控频道 / 画质偏好）与签到组原样保留。
    sources: [
      {from: "tg", keys: ["tg_monitor_enabled"], groupTitle: "频道监控"},
      {from: "tg", keys: ["tg_api_id", "tg_api_hash", "tg_session"], groupTitle: "TG账号"},
      {
        from: "tg",
        keys: ["tg_monitor_interval_minutes", "tg_monitor_max_items"],
        groupTitle: "监控频道",
      },
      {
        from: "tg",
        keys: [
          "tg_quality_preference_enabled",
          "tg_quality_resolution_order",
          "tg_quality_codec_order",
          "tg_quality_hdr_order",
          "tg_quality_preferred_groups",
        ],
        groupTitle: "画质偏好（全局）",
      },
      {from: "checkin"},
      // 3.9.7 P1-14：洗版归属移回其他功能（渠道管理页签）；P1-16：
      // 恢复独立“网盘洗版”组（只有启用开关，原型洗版页第一组）。
      {from: "upgrade", keys: ["enable_cloud_upgrade"], groupTitle: "网盘洗版"},
      {from: "upgrade", exclude: ["enable_cloud_upgrade"]},
    ],
  },
];

export function createTabSections(options, config = {}) {
  const legacy = createLegacySections(options, config);
  const sections = TAB_LAYOUT.map((tab) => assembleTaskSection(tab, legacy));
  // 3.9.1：驱动页签首组改名“运行设置”（原型驱动页无此组，保留为
  // 插件总开关组；basic.js 里原名“全局运行”，只改页签呈现，不动
  // 上面 {from: "basic", keys: DRIVE_BASIC_KEYS} 这一行——
  // 就绪门控测试按字面量断言它存在）。
  const drive = sections.find((s) => s.value === "drive");
  if (drive?.groups?.length) drive.groups[0].title = "运行设置";
  return sections;
}

// 3.9.1：订阅同步 segbar 的管理/榜单两页是订阅页签的分组切片。
// 放这里而不是 Config.vue——旧 13 技术分组的 section value 不进
// 设置弹窗导航逻辑（见 tests/test_config_settings_ui_1_10_5.py，
// Config.vue 里不得出现 "subscribe" 字面量）。
export const SUBSCRIBE_MANAGE_GROUP_TITLES = Object.freeze([
  "订阅接管",
  "接管设置",
  "订阅行为",
  "订阅范围",
  "选源与跳过",
  "提供方",
]);

// 3.9.2：订阅同步 segbar 的 4 页（复刻原型订阅同步 4 子页），
// 设置弹窗（Config.vue）与工作台订阅页签（SubscribeTab.vue）共用
// 同一份，不两处手抄——改一处即改两处，不搞出两套不同行为。
// 默认页为第一页“订阅管理”。
export const SUBSCRIBE_SYNC_SUBVIEWS = Object.freeze([
  {value: "manage", label: "订阅管理", icon: "mdi-format-list-bulleted"},
  {value: "rank", label: "榜单自动订阅", icon: "mdi-trophy-outline"},
  {value: "channels", label: "搜索渠道", icon: "mdi-magnify"},
  {value: "transfer", label: "下载转存", icon: "mdi-cloud-download-outline"},
]);

export function subscribeSyncSubSections(tabSections) {
  const groups = (tabSections || []).find((s) => s.value === "subscribe")?.groups || [];
  return {
    manage: {
      value: "subscribe-manage",
      title: "订阅管理",
      groups: groups.filter((g) => SUBSCRIBE_MANAGE_GROUP_TITLES.includes(g?.title)),
    },
    rank: {
      value: "subscribe-rank",
      title: "榜单自动订阅",
      groups: groups.filter((g) => !SUBSCRIBE_MANAGE_GROUP_TITLES.includes(g?.title)),
    },
  };
}
