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
// origin 属于旧高级分组（organize/checkin/strm/emby/drive/upgrade）的
// 字段打上 advanced: true；assembleTaskSection 把全高级的组收成
// “高级 · 原标题”默认折叠组，由 ConfigSection 的分组折叠记忆展开，
// 不再经 Config.vue 的全局开关做字段级隐藏（3.7.7 收拢；常用设置与
// 搜索不受折叠影响）。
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
  "platform_transfer_history_enabled",
  "title_subscribe_enabled",
  "subscribe_all_missing_seasons",
  "subscribe_skip_season_zero",
  "subscribe_season_limit",
];
const BASIC_SETUP_KEYS = [
  "enabled",
  "show_sidebar_nav",
  "agent_enabled",
  "direct_transfer_enabled",
  "mp_base_url",
  "period_episode_rules",
  "media_server_ignore_paths",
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
// notify 里属于 STRM 的入库通知 4 键 + 媒体库通知 5 键。
const STRM_NOTIFY_KEYS = [
  "media_server_refresh_enabled",
  "emby_mediainfo_enabled",
  "media_server_refresh_delay",
  "media_server_path_mappings",
  "platform_media_sync_enabled",
  "platform_deep_delete_enabled",
  "platform_deep_delete_title_keywords",
  "media_library_webhook_urls",
  "media_library_webhook_help",
];

const TASK_LAYOUT = [
  {
    value: "basic",
    title: "基础设置",
    icon: "mdi-cog-outline",
    sources: [{from: "basic", keys: BASIC_SETUP_KEYS}],
  },
  {
    value: "subscribe-sync",
    title: "订阅同步",
    icon: "mdi-sync",
    sources: [
      {from: "basic", keys: TRACKING_BASIC_KEYS},
      {from: "subscribe"},
      {from: "subsources"},
      {from: "search"},
      {from: "upgrade"},
      // transfer 整组搬迁，只剔掉另有归属的 10 键（整理 6 + STRM 3 +
      // 跨盘缓存目录 1）；下载转存页属订阅同步分类，见
      // components/config/DownloadTransferPage.vue。
      {
        from: "transfer",
        exclude: [...ORGANIZE_TRANSFER_KEYS, ...STRM_TRANSFER_KEYS, "cross_transfer_download_path"],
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
      {from: "drive"},
      {from: "organize"},
      {from: "transfer", keys: ORGANIZE_TRANSFER_KEYS, groupTitle: "整理开关"},
      {from: "transfer", keys: ["cross_transfer_download_path"], groupTitle: "本地缓存"},
    ],
    subtabsFrom: "drive",
  },
  {
    value: "strm-gen",
    title: "STRM生成",
    icon: "mdi-file-video-outline",
    sources: [
      {from: "strm"},
      {from: "emby"},
      {from: "basic", keys: ["media_servers"], groupTitle: "媒体库"},
      {from: "notify", keys: STRM_NOTIFY_KEYS},
      {from: "transfer", keys: STRM_TRANSFER_KEYS, groupTitle: "本地媒体与刮削"},
    ],
  },
  {
    value: "other",
    title: "其他功能",
    icon: "mdi-dots-horizontal",
    sources: [{from: "tg"}, {from: "checkin"}],
  },
  {
    value: "system",
    title: "系统配置",
    icon: "mdi-cog-transfer-outline",
    sources: [{from: "notify", keys: NOTIFY_SYSTEM_KEYS}],
  },
];

// 3.7.7：高级收拢——组内字段若全是 advanced（旧高级分组来源：
// organize/checkin/strm/emby/drive/upgrade，见 ADVANCED_FIELD_ORIGINS），
// 整组改名“高级 · 原标题”并默认折叠（defaultCollapsed），由 ConfigSection
// 的分组折叠记忆（localStorage，按标题记）记住展开状态；核心组不动。
// 只改呈现：字段一个不少、key/默认值/类型全不动，字段本身仍带
// advanced: true 标记（高级计数与搜索口径不变）。全高级组与核心组在
// 现状里天然不混排（见 tests/test_csx_settings_tidy_3_7_7.py 的断言），
// 故此处按“整组全高级”判定即可，无需组内拆分。
function markAdvancedGroups(groups) {
  return (groups || []).map((group) => {
    const fields = group.fields || [];
    if (fields.length && fields.every((field) => field?.advanced)) {
      return {...group, title: `高级 · ${group.title}`, defaultCollapsed: true};
    }
    return group;
  });
}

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
        if (group.hint) target.hint = group.hint;
        // 3.7.9：source 可用 groupHint 给重组后的组补一句话说明
        // （如整理页签的“整理开关”，原组本身无 hint）。
        if (source.groupHint) target.hint = source.groupHint;
        if (group.tab) target.tab = group.tab;
        if (group.beforeTabs) target.beforeTabs = true;
        if (group.hideHeading) target.hideHeading = true;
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
    groups: markAdvancedGroups(groups),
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
  const resourceTypeItems = createResourceTypeItems(options, config);
  // 字段定义的唯一来源：13 个旧 section 创建函数（调用顺序与 v1.29.4 一致，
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
  };
}

export function createConfigSections(options, config = {}) {
  return TASK_LAYOUT.map((task) => assembleTaskSection(task, createLegacySections(options, config)));
}
