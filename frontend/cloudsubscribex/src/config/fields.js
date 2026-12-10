import {createBasicSection} from "./fields/basic.js";
import {createDriveSection} from "./fields/drive/index.js";
import {createCloudDriveItems, createResourceTypeItems} from "./fields/helpers.js";
import {createNotifySection} from "./fields/notify.js";
import {createOrganizeSection} from "./fields/organize.js";
import {createSearchSection} from "./fields/search/index.js";
import {createTransferSection} from "./fields/transfer.js";
import {createUpgradeSection} from "./fields/upgrade.js";
import {createSubscribeSection} from "./fields/subscribe.js";
import {createSubsourcesSection} from "./fields/subsources.js";
import {createCheckinSection} from "./fields/checkin.js";
import {createTgMonitorSection} from "./fields/tg.js";
import {createStrmSection} from "./fields/strm.js";
import {createEmbyProxySection} from "./fields/emby.js";
import {createSystemSection} from "./fields/system.js";

// 3.8.0：设置页 6 组按 115STRM 风格重排（基础设置 / 订阅同步 /
// 网盘管理 / STRM生成 / 其他功能 / 系统配置）；静态项现为 251
//（漏斗 11 键删、驱动静态兜底 30 项入，见
// tests/test_config_regroup_1_29_5.py 的 TASK_COUNTS）。
// #46 §6：七页签的字段排布另见 ./tabFields.js 的 TAB_LAYOUT——同样
// 只按 key 挑字段重组同一批 legacy 定义，不复制定义；设置弹窗仍用
// 下面这 6 组（全部设置兜底），页签是按模块的第二种呈现，不是第二份定义。
// 字段定义仍由各 create*Section 产出（每 key 只定义一次），这里只按 key
// 挑字段重组，不复制定义；同一任务组内同名子分组自动合并（订阅同步的两个
// “运行设置”合为一组）。后端动态下发的网盘驱动 / 搜索渠道 schema 不动，
// 仍按原方式挂接（drive → 网盘管理，search → 订阅同步）。
// 3.9.1：origin 属于旧高级分组（organize/checkin/strm/emby/drive/upgrade）的
// 字段仍打上 advanced: true（高级计数与搜索口径不变）；但组不再改名
// “高级 · 原标题”、不再默认折叠——复刻原型里这些组都是展开的原名，
// 折叠收拢是 3.7.7 的旧做法，3.9.1 按原型撤掉。
const ADVANCED_FIELD_ORIGINS = new Set(["organize", "checkin", "strm", "emby", "drive", "upgrade"]);

// 每项 source：from = 旧 section value；keys 缺省时整组搬迁；exclude
// 用于整组搬迁时剔掉另有归属的键；groupTitle 缺省时沿用原分组标题
//（仅 cloud_drive / media_servers 两个单字段跨组时改名）。
// 3.8.0：设置页按 115STRM 风格重排为 6 组（复刻原型左栏分组）：
// 基础设置 / 订阅同步 / 网盘管理 / STRM生成 / 其他功能 / 系统配置。
// 只按 key 从同一批 legacy 定义里挑字段重组，不复制定义；
// 漏斗 11 键已删，驱动静态兜底 30 项新入，定时 cron 改间隔键。
const TRACKING_BASIC_KEYS = [
  "cron",
  "takeover_new_subscribes",
  "block_system_subscribe",
  "block_start_time",
  "block_end_time",
  "platform_download_policy",
  "platform_download_strategy",
  "platform_transfer_history_enabled",
  "title_subscribe_enabled",
  "subscribe_all_missing_seasons",
  "subscribe_skip_season_zero",
  "subscribe_season_limit",
];
// 3.9.7 P1-13：基础页“提供方设置”组的 3 键搬到订阅同步“提供方”组
//（审计 B6/B7：基础页错位 + 与订阅管理页签重复）。tabFields.js 的
// SUBSCRIBE_PROVIDER_KEYS 另有 cloud_drive（工作台订阅页签用）；
// 设置弹窗里 cloud_drive 的归属仍是网盘管理“转存目标”，这里不重复列——
// basic_keys 统计要求同一源内无重复键。
const SUBSCRIBE_PROVIDER_KEYS = ["mp_base_url", "period_episode_rules", "media_server_ignore_paths"];

// 3.9.7 P1-13：基础设置只留全局运行 4 键。mp_base_url /
// period_episode_rules / media_server_ignore_paths 不再进基础页——
// 它们搬到订阅同步“提供方”组（见 SUBSCRIBE_PROVIDER_KEYS）。
const BASIC_SETUP_KEYS = [
  "enabled",
  "show_sidebar_nav",
  "agent_enabled",
  "direct_transfer_enabled",
];
// transfer 里属于整理的 6 键（tabFields.js 的 ORGANIZE_TRANSFER_KEYS
// 同一份列表，归网盘管理“整理开关”组）。
const ORGANIZE_TRANSFER_KEYS = [
  "mp_organize_after_share_save",
  "organize_subtitles",
  "subtitle_traditional_to_simplified",
  "organize_after_upload",
  "organize_staging_path",
  "organize_staging_cleanup",
];
// transfer 里属于 STRM 的 3 键（归 STRM生成“本地媒体与刮削”组）。
const STRM_TRANSFER_KEYS = ["local_resource_path", "nfo_scrape_enabled", "image_scrape_enabled"];
// notify 里属于系统配置的 9 键（消息通知 + 模板 + Webhook）。
const NOTIFY_SYSTEM_KEYS = [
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
// 3.9.1：原型网盘驱动页上传分组的键位（legacy drive“网盘驱动”组内按此拆分）。
// 单一事实来源：tabFields.js 的驱动页签与下面 TASK_LAYOUT 的网盘管理
// 共用同一份键表，不两处手抄。
export const DRIVE_ENGINE_KEYS = [
  "upload_engine",
  "upload_verify_enabled",
  "upload_verify_retries",
  "upload_resume_enabled",
];
export const DRIVE_TUNING_KEYS = [
  "cross_transfer_upload_concurrency",
  "cross_transfer_upload_partsize_mb",
  "cross_transfer_daily_upload_limit_gb",
  "upload_rate_limit",
  "cross_transfer_backpressure_threshold",
];
export const DRIVE_BREAKER_KEYS = [
  "cross_transfer_upload_breaker_threshold",
  "cross_transfer_upload_breaker_cooldown_seconds",
  "upload_429_backoff_base_delay",
  "upload_429_backoff_factor",
  "upload_429_backoff_max_delay",
];
export const DRIVE_PROXY_KEYS = [
  "cross_transfer_upload_proxy",
  "cross_transfer_upload_proxy_username",
  "cross_transfer_upload_proxy_password",
];
// 115账号 4 键 + 请求超时 9 键（组名不变，原样保留）。
export const DRIVE_ACCOUNT_KEYS = ["account_info", "cookies", "p115_transfer_path", "p115_media_path"];
export const DRIVE_TIMEOUT_KEYS = [
  "timeout_enabled",
  "timeout_default_connect",
  "timeout_default_pool",
  "timeout_default_read",
  "timeout_default_write",
  "timeout_slow_connect",
  "timeout_slow_pool",
  "timeout_slow_read",
  "timeout_slow_write",
];
// 3.9.7 P1-11：请求超时控制从网盘管理移回数据增强页。原型只有 4 项，
// 后端 9 键一个不丢，按以下映射分两组：
// - 主组 4 项：启用 / 普通连接超时 / 普通读写超时 / 慢速读写超时。
//   “普通读写超时”与“慢速读写超时”各只对应读方向（read 默认 60 /
//   300），写方向（write 默认同值）是独立键，见高级折叠组——字段系
//   统一键一值，无法用一个控件同时写两个键，不做假同步。
// - 高级折叠组 5 项：普通连接池超时 / 普通写入超时 / 慢操作连接超时 /
//   慢操作连接池超时 / 慢操作写入超时（原型外细分，后端真实字段）。
export const DRIVE_TIMEOUT_MAIN_KEYS = [
  "timeout_enabled",
  "timeout_default_connect",
  "timeout_default_read",
  "timeout_slow_read",
];
export const DRIVE_TIMEOUT_EXTRA_KEYS = [
  "timeout_default_pool",
  "timeout_default_write",
  "timeout_slow_connect",
  "timeout_slow_pool",
  "timeout_slow_write",
];

// 已按原型组拆分的驱动键（兜底 source 用 exclude 剔掉它们，只收动态新字段）。
export const DRIVE_PICKED_KEYS = [
  ...DRIVE_ACCOUNT_KEYS,
  ...DRIVE_ENGINE_KEYS,
  ...DRIVE_TUNING_KEYS,
  ...DRIVE_BREAKER_KEYS,
  ...DRIVE_PROXY_KEYS,
  ...DRIVE_TIMEOUT_KEYS,
];

const TASK_LAYOUT = [
  {
    value: "basic",
    title: "基础设置",
    icon: "mdi-cog-outline",
    sources: [
      {from: "basic", keys: BASIC_SETUP_KEYS},
      // 3.9.7 P1-13：账号凭证 / 直链与 STRM / 媒体扩展名回基础页。
      // account_info + cookies 在驱动页 115账号组里也保留（原型两页
      // 都有 115 凭证入口；同一 key 两处共用同一份定义与值）。
      // strm_base_url / strm_url_template 在 STRM 生成页生成设置组里
      // 也保留（原型两页都有）。通知模板例外：不搬回基础页，2026-12-02
      // 定稿“通知模板用 MP 自带的”优先于原型（见任务书 P1-13）。
      {from: "drive", keys: ["account_info", "cookies"], groupTitle: "账号凭证"},
      {from: "strm", keys: ["strm_base_url", "strm_url_template"], groupTitle: "直链与 STRM"},
      {from: "transfer", keys: ["video_extensions", "subtitle_extensions"], groupTitle: "媒体扩展名"},
    ],
  },
  {
    value: "subscribe-sync",
    title: "订阅同步",
    icon: "mdi-sync",
    sources: [
      {from: "basic", keys: TRACKING_BASIC_KEYS},
      // 3.9.7 P1-13：提供方组（原基础页“提供方设置”3 键）——接管相关
      // 之后、榜单源之前，与工作台订阅页签的提供方组同名同义。
      {from: "basic", keys: SUBSCRIBE_PROVIDER_KEYS, groupTitle: "提供方"},
      {from: "subscribe"},
      {from: "subsources"},
      {from: "search"},
      // 3.9.7 P1-14：洗版移回其他功能，不再收进订阅同步。
      // transfer 整组搬迁，只剔掉另有归属的 12 键（整理 6 + STRM 3 +
      // 跨盘缓存目录 1 + 媒体扩展名 2，见基础页）；下载转存页属订阅
      // 同步分类，见 components/config/DownloadTransferPage.vue。
      {
        from: "transfer",
        exclude: [
          ...ORGANIZE_TRANSFER_KEYS,
          ...STRM_TRANSFER_KEYS,
          "cross_transfer_download_path",
          "video_extensions",
          "subtitle_extensions",
        ],
      },
    ],
    // 子页签取 search（通用设置在首位）与 subsources（榜单源）两路并集。
    subtabsFrom: ["search", "subsources"],
  },
  {
    value: "drive-mgmt",
    title: "网盘管理",
    icon: "mdi-harddisk",
    sources: [
      {from: "basic", keys: ["cloud_drive"], groupTitle: "转存目标"},
      // 3.9.1：驱动组按原型拆成 115账号 / 上传引擎 / 上传调参 /
      // 熔断与退避 / 上传代理 / 请求超时（与页签同一份键表），不再
      // 是“网盘驱动”一个 17 键大组；subtabsFrom 已删——modal 里
      // 不再渲染只剩“115”一项的横向 tab 条。
      {from: "drive", keys: DRIVE_ACCOUNT_KEYS},
      {from: "drive", keys: DRIVE_ENGINE_KEYS, groupTitle: "上传引擎"},
      {from: "drive", keys: DRIVE_TUNING_KEYS, groupTitle: "上传调参"},
      {from: "drive", keys: DRIVE_BREAKER_KEYS, groupTitle: "熔断与退避"},
      {from: "drive", keys: DRIVE_PROXY_KEYS, groupTitle: "上传代理"},
      // 3.9.7 P1-11：请求超时控制移回系统配置·数据增强页，不再挂网盘管理。
      // 3.9.7 P1-15：驱动测试组进设置弹窗（复用体检，不新开后端端点）。
      {from: "system", keys: ["drive_test"], groupTitle: "驱动测试"},
      // 兜底：后端动态 schema 里本表未列的新字段仍进网盘管理（用动态组
      // 自身标题，不丢字段、不重复——已拆分的键由 exclude 剔掉）。
      {from: "drive", exclude: DRIVE_PICKED_KEYS},
      {from: "organize"},
      {from: "transfer", keys: ORGANIZE_TRANSFER_KEYS, groupTitle: "整理开关"},
      {from: "transfer", keys: ["cross_transfer_download_path"], groupTitle: "本地缓存"},
    ],
  },
  {
    value: "strm-gen",
    title: "STRM生成",
    icon: "mdi-file-video-outline",
    sources: [
      {from: "strm"},
      // 3.9.1：Emby反代启用开关单拆“Emby反代”组（原型 Emby反代页
      // 第一组），其余三项进“反代设置”；媒体信息 5 键从入库通知 /
      // 媒体库通知收进“媒体信息”组（与页签同形）。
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
    value: "other",
    title: "其他功能",
    icon: "mdi-dots-horizontal",
    sources: [
      // 3.9.7 P1-16：频道监控恢复独立组（启用开关不再塞进 TG 账号组）。
      {from: "tg", keys: ["tg_monitor_enabled"], groupTitle: "频道监控"},
      {from: "tg", exclude: ["tg_monitor_enabled"]},
      {from: "checkin"},
      // 3.9.7 P1-14：洗版归属移回其他功能；P1-16：恢复独立“网盘洗版”组
      // （只有启用开关，原型洗版页第一组），其余 4 组原样跟在后面。
      {from: "upgrade", keys: ["enable_cloud_upgrade"], groupTitle: "网盘洗版"},
      {from: "upgrade", exclude: ["enable_cloud_upgrade"]},
    ],
  },
  {
    value: "system",
    title: "系统配置",
    icon: "mdi-cog-transfer-outline",
    sources: [
      // 3.9.7 P1-11：系统配置 3 子页——缓存清理是组件页（见 Config.vue
      // 的 CacheCleanupSection，不占字段组）；数据增强与高级配置如下。
      // 消息通知 + Webhook 无原型子页可归，留在高级配置子页（见
      // TASK_SUBVIEW_TITLES 的 advanced 默认桶）；通知模板 3 键按
      // 2026-12-02 定稿保留在系统配置，不搬回基础页。
      {from: "system", keys: ["storage_module"], groupTitle: "存储模块"},
      {from: "drive", keys: DRIVE_TIMEOUT_MAIN_KEYS, groupTitle: "请求超时控制"},
      {
        from: "drive",
        keys: DRIVE_TIMEOUT_EXTRA_KEYS,
        groupTitle: "请求超时（高级）",
        // 唯一一处 defaultCollapsed（见 tests/test_config_regroup_1_29_5.py
        // 的 carve-out）：原型外 5 项细分默认折叠，主组 4 项常显。
        defaultCollapsed: true,
      },
      {from: "system", keys: ["log_level", "doctor_run", "diagnostic_export"], groupTitle: "高级配置"},
      {from: "notify", keys: NOTIFY_SYSTEM_KEYS},
    ],
  },
];

export function assembleTaskSection(task, legacy) {
  const groupsByTitle = new Map();
  const groups = [];
  for (const source of task.sources) {
    const origin = legacy[source.from];
    const advanced = ADVANCED_FIELD_ORIGINS.has(source.from);
    const wanted = source.keys ? new Set(source.keys) : null;
    const excluded = source.exclude ? new Set(source.exclude) : null;
    for (const group of origin?.groups || []) {
      const picked = (group.fields || []).filter(
        (field) =>
          field?.key && (!wanted || wanted.has(field.key)) && (!excluded || !excluded.has(field.key)),
      );
      if (!picked.length) continue;
      const title = source.groupTitle || group.title;
      let target = groupsByTitle.get(title);
      if (!target) {
        target = {title, icon: group.icon, fields: []};
        if (group.hint && (!source.groupTitle || source.groupTitle === group.title)) target.hint = group.hint;
        // 3.7.9：source 可用 groupHint 给重组后的组补一句话说明
        // （如整理页签的“整理开关”，原组本身无 hint）。
        if (source.groupHint) target.hint = source.groupHint;
        if (group.tab) target.tab = group.tab;
        if (group.beforeTabs) target.beforeTabs = true;
        if (group.hideHeading) target.hideHeading = true;
        // 3.9.7 P1-11：source 可声明 defaultCollapsed（目前唯一用处
        // 是请求超时高级折叠组；ConfigSection 按此默认折叠该组）。
        if (source.defaultCollapsed) target.defaultCollapsed = true;
        groupsByTitle.set(title, target);
        groups.push(target);
      }
      for (const field of picked) {
        target.fields.push(advanced ? {...field, advanced: true} : field);
      }
    }
  }
  const section = {
    value: task.value,
    title: task.title,
    icon: task.icon,
    groups,
  };
  if (task.subtabsFrom) {
    // subtabsFrom 可为单个 section 或数组（订阅同步取 search +
    // subsources 两路并集，按值去重，顺序即数组顺序）。
    const fromList = Array.isArray(task.subtabsFrom) ? task.subtabsFrom : [task.subtabsFrom];
    const seen = new Set();
    const subtabs = [];
    for (const from of fromList) {
      for (const tab of legacy[from]?.subtabs || []) {
        if (tab?.value && !seen.has(tab.value)) {
          seen.add(tab.value);
          subtabs.push(tab);
        }
      }
    }
    if (subtabs.length) section.subtabs = subtabs;
  }
  return section;
}

export function createLegacySections(options, config = {}) {
  const cloudDriveItems = createCloudDriveItems(options);
  const resourceTypeItems = createResourceTypeItems(options);
  // 字段定义的唯一来源：14 个旧 section 创建函数（调用顺序与 v1.29.4 一致，
  // 只产出定义，不再直接决定页面分组）。
  return {
    basic: createBasicSection(cloudDriveItems, options),
    transfer: createTransferSection(options),
    organize: createOrganizeSection(),
    subscribe: createSubscribeSection(options),
    subsources: createSubsourcesSection(),
    checkin: createCheckinSection(options),
    tg: createTgMonitorSection(),
    strm: createStrmSection(),
    emby: createEmbyProxySection(),
    drive: createDriveSection(options),
    search: createSearchSection(resourceTypeItems, options),
    upgrade: createUpgradeSection(options),
    notify: createNotifySection(options),
    system: createSystemSection(),
  };
}

// 3.9.7 P1-10：设置弹窗 6 组 16 子页的 segbar 定义（复刻原型左栏 6 组
// 16 子页；订阅同步的 4 子页仍在 tabFields.js 的 SUBSCRIBE_SYNC_SUBVIEWS，
// 不两处手抄）。原型单页分组（基础设置）不渲染 segbar——见原型
// renderSegbar：pages.length <= 1 时 segbar 隐藏；这里仍列出单项，
// 供 Config.vue 统一取“当前分组第一子页”用。
export const TASK_SUBVIEWS = Object.freeze({
  basic: Object.freeze([{value: "main", label: "基础设置", icon: "mdi-cog-outline"}]),
  "drive-mgmt": Object.freeze([
    {value: "organize", label: "网盘整理", icon: "mdi-folder-move-outline"},
    {value: "drive", label: "网盘驱动", icon: "mdi-cloud-cog-outline"},
  ]),
  "strm-gen": Object.freeze([
    {value: "gen", label: "STRM生成", icon: "mdi-file-video-outline"},
    {value: "clean", label: "分享清理", icon: "mdi-trash-can-outline"},
    {value: "emby", label: "Emby反代", icon: "mdi-server"},
  ]),
  other: Object.freeze([
    {value: "channel", label: "渠道管理", icon: "mdi-telegram"},
    {value: "signin", label: "签到服务", icon: "mdi-calendar-check-outline"},
    {value: "upgrade", label: "洗版", icon: "mdi-auto-fix"},
  ]),
  system: Object.freeze([
    {value: "cache", label: "缓存清理", icon: "mdi-trash-can-outline"},
    {value: "enhance", label: "数据增强", icon: "mdi-database"},
    {value: "advanced", label: "高级配置", icon: "mdi-tune-vertical"},
  ]),
});

// 各子页按分组标题切片的显式归属。只列需要“挑出来”的子页；其余子页
// （drive / gen / signin / advanced / main）取本分组未被挑走的全部
// 分组——动态组（如签到渠道组）标题事先未知，落默认桶不丢失。
// clean / cache 是组件页（ShareCleanupSection / CacheCleanupSection），
// 不占 ConfigSection 分组，这里不列。
const TASK_SUBVIEW_TITLES = Object.freeze({
  "drive-mgmt": Object.freeze({
    organize: Object.freeze(["网盘整理", "整理范围", "定时整理", "整理开关"]),
  }),
  "strm-gen": Object.freeze({
    emby: Object.freeze(["Emby反代", "反代设置", "媒体信息"]),
  }),
  other: Object.freeze({
    channel: Object.freeze(["频道监控", "TG 账号", "监控频道", "画质偏好（全局）"]),
    upgrade: Object.freeze(["网盘洗版", "洗版功能", "入库择优（按体积）", "洗版范围", "洗版参数"]),
  }),
  system: Object.freeze({
    enhance: Object.freeze(["存储模块", "请求超时控制", "请求超时（高级）"]),
  }),
});

export function taskSubViewsFor(sectionValue) {
  return TASK_SUBVIEWS[sectionValue] || [];
}

export function taskSubSection(section, subviewValue) {
  if (!section) return null;
  const subviews = taskSubViewsFor(section.value);
  const subview = subviews.find((item) => item.value === subviewValue) || null;
  // clean / cache 是组件页（ShareCleanupSection / CacheCleanupSection），
  // 不占 ConfigSection 分组：这里只返回空分组壳，Config.vue 按子页值
  // 挂组件，不按分组渲染。
  if (subviewValue === "clean" || subviewValue === "cache") {
    return {
      value: `${section.value}-${subviewValue}`,
      title: subview?.label || section.title,
      icon: subview?.icon || section.icon,
      groups: [],
    };
  }
  const claimed = new Set(
    Object.values(TASK_SUBVIEW_TITLES[section.value] || {}).flatMap((titles) => titles),
  );
  const wanted = TASK_SUBVIEW_TITLES[section.value]?.[subviewValue];
  const groups = (section.groups || []).filter((group) =>
    wanted ? wanted.includes(group?.title) : !claimed.has(group?.title),
  );
  return {
    value: `${section.value}-${subviewValue}`,
    title: subview?.label || section.title,
    icon: subview?.icon || section.icon,
    groups,
  };
}

export function createConfigSections(options, config = {}) {
  return TASK_LAYOUT.map((task) => assembleTaskSection(task, createLegacySections(options, config)));
}
