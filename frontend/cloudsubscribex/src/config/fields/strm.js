import {enabled} from "./helpers.js";

/** STRM 生成与播放：转存后写 .strm、增量补齐、全量校准。 */
export function createStrmSection() {
  return {
    value: "strm",
    title: "STRM 与播放",
    icon: "mdi-file-video-outline",
    groups: [
      {
        // 3.9.1：原型 STRM 生成页第一组——只有总开关；地址与模板
        // 另成“生成设置”组（字段不动，只拆组）。
        title: "STRM 生成",
        icon: "mdi-file-video-outline",
        fields: [
          {
            key: "strm_generate_enabled",
            label: "转存后生成 STRM",
            type: "switch",
            hint: "转存成功后为视频文件写同名 .strm",
            detail: "内容是一条指向播放地址的 URL；下面的「播放地址前缀」留空时本项会被自动关闭（不写任何 .strm）。",
            cols: 4,
          },
        ],
      },
      {
        title: "生成设置",
        icon: "mdi-file-plus-outline",
        fields: [
          {
            key: "strm_base_url",
            label: "播放地址前缀",
            type: "text",
            placeholder: "http://192.168.1.10:3000",
            hint: "只填「协议://主机:端口」，留空关闭 STRM 生成",
            detail: "插件自动补 /api/v1/plugin/CloudSubscribeX/redirect（内置 302 反代）；增量补齐与全量校准也随之停摆。",
            cols: 8,
            show: enabled("strm_generate_enabled"),
          },
          {
            key: "strm_url_template",
            label: "STRM 内容模板",
            type: "textarea",
            hint: "支持 {base_url} 等变量，留空用内置模板",
            detail: "支持 {base_url}、{pickcode}、{file_name}、{file_path} 等变量；插件自带 /redirect 端点。",
            cols: 12,
            show: enabled("strm_generate_enabled"),
          },
        ],
      },
      {
        // dev.19：115STRM 式同步范围——全量/增量目录对各一组，黑名单。
        // 只生成目录对里的内容，目录对之外的绝不生成。
        title: "同步目录范围",
        icon: "mdi-folder-sync-outline",
        fields: [
          {
            key: "strm_full_sync_paths",
            label: "全量同步目录对",
            type: "sync-path-pairs",
            showEnabled: true,
            localPlaceholder: "/strm/115网盘/电影",
            remotePlaceholder: "/Alist/影视/moviepilot/媒体库/电影",
            addLabel: "添加目录对",
            hint: "每行一对：本地目录 → 网盘目录；全量校准只扫这些目录",
            detail: "每行开关可停用某一对（存为行尾 #0）。留空则全量走旧单根（扫整个网盘根目录），也不再按范围清理。",
            cols: 12,
            show: enabled("strm_generate_enabled"),
          },
          {
            key: "strm_increment_sync_paths",
            label: "增量同步目录对",
            type: "sync-path-pairs",
            localPlaceholder: "/strm/115网盘/电影",
            remotePlaceholder: "/Alist/影视/moviepilot/媒体库/电影",
            addLabel: "添加目录对",
            hint: "每行一对：本地目录 → 网盘目录；增量补齐只扫这些目录",
            detail: "留空则增量走旧单根（扫整个网盘根目录）。",
            cols: 12,
            show: enabled("strm_generate_enabled"),
          },
          {
            key: "strm_generate_blacklist",
            label: "生成黑名单",
            type: "textarea-list",
            placeholder: "样片",
            hint: "每行一个关键词，文件名含它（不分大小写）就不生成",
            detail: "只拦新生成：已有的 .strm 不会因此被删。默认空，即不过滤。",
            cols: 12,
            rows: 1,
            show: enabled("strm_generate_enabled"),
          },
        ],
      },
      {
        title: "增量补齐",
        icon: "mdi-timer-sand",
        fields: [
          {
            key: "strm_increment_enabled",
            label: "定时补齐缺失 STRM",
            type: "switch",
            default: false,
            hint: "按间隔比对网盘目录树，只写缺失的 .strm",
            detail: "不改写已有文件；与「每天全量校准」互补（高频补缺 vs 每天兜底+可比对内容），依赖上面的「转存后生成 STRM」开启。",
            cols: 4,
            show: enabled("strm_generate_enabled"),
          },
          {
            key: "strm_increment_minutes",
            label: "间隔（分钟）",
            type: "number",
            min: 1,
            max: 1440,
            default: 10,
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_increment_enabled),
          },
          {
            key: "strm_increment_budget",
            label: "单轮时间预算（秒）",
            type: "number",
            min: 10,
            max: 3600,
            default: 180,
            hint: "超时即停，下一轮继续，避免长时间占锁",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_increment_enabled),
          },
        ],
      },
      {
        title: "全量校准",
        icon: "mdi-magnify-scan",
        fields: [
          {
            key: "strm_full_scan_enabled",
            label: "每天全量校准",
            type: "switch",
            default: false,
            hint: "每天 05:10 遍历媒体库，补齐缺失的 STRM",
            detail: "可选覆盖内容不一致的旧文件；不删除任何网盘文件。与增量补齐同时开启时互不冲突：两者都只写缺失文件。",
            cols: 4,
            show: enabled("strm_generate_enabled"),
          },
          {
            key: "strm_full_scan_overwrite_mode",
            label: "全量覆盖模式",
            type: "select",
            items: [
              {title: "只重写内容不一致的（推荐）", value: "smart"},
              {title: "无条件全部重写", value: "always"},
              {title: "只补缺失，不改存量", value: "skip"},
            ],
            default: "smart",
            hint: "smart=模板或地址变了自动重写；always=每次全量都重写全部文件",
            detail: "模板/播放地址变更后选 smart 即可让存量 STRM 跟上；旧布尔开关已自动迁移。",
            cols: 4,
            show: enabled("strm_generate_enabled"),
          },
          {
            key: "strm_full_scan_now",
            label: "立即全量校准",
            type: "cleanup-residue",
            endpoint: "plugin/CloudSubscribeX/strm/full_scan",
            hint: "后台执行，进度与结果写入插件日志",
            cols: 4,
            show: enabled("strm_generate_enabled"),
          },
        ],
      },
      {
        // dev.19：remove_unless 清理（抄 115STRM）——本地有、目录对范围里
        // 无的 .strm 就删；占比超阈值先攒 3 个数据点看稳不稳定，稳定了才删。
        title: "清理无效 STRM",
        icon: "mdi-delete-sweep-outline",
        fields: [
          {
            key: "strm_full_sync_remove_unless_strm",
            label: "全量后清理无效 STRM",
            type: "switch",
            default: true,
            hint: "全量校准后删掉本地有、网盘目录对里无的 .strm",
            detail: "只删本地指针文件，不动网盘视频。占比超阈值时先攒 3 次数据、稳定了才删；本轮有生成失败或遍历中断时跳过。",
            cols: 4,
            show: enabled("strm_generate_enabled"),
          },
          {
            key: "strm_full_sync_remove_unless_dir",
            label: "顺带删空目录",
            type: "switch",
            default: true,
            hint: "删 .strm 后被掏空的父目录一并删掉（只到本地根）",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_full_sync_remove_unless_strm),
          },
          {
            key: "strm_full_sync_remove_unless_file",
            label: "顺带删关联文件",
            type: "switch",
            default: false,
            hint: "删 .strm 时顺带删同主干 .nfo/.jpg",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_full_sync_remove_unless_strm),
          },
          {
            key: "strm_full_sync_remove_unless_max_threshold",
            label: "全量删除占比阈值（%）",
            type: "number",
            min: 0,
            max: 100,
            default: 10,
            hint: "待删占比超它就先不删，攒数据看稳定性",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_full_sync_remove_unless_strm),
          },
          {
            key: "strm_full_sync_cleanup_confirm_mode",
            label: "清理二次确认",
            type: "select",
            items: [
              {title: "直接删除", value: "none"},
              {title: "UI 确认后删除", value: "plugin_ui"},
            ],
            default: "none",
            hint: "删除前是否先进入待确认队列",
            detail: "UI 确认模式下，全量清理只登记待删清单，到「清理待确认」里执行；配合 /strm_cleanup/pending|execute|cancel API。",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_full_sync_remove_unless_strm),
          },
          {
            key: "strm_full_sync_remove_unless_stable_threshold",
            label: "全量稳定阈值（%）",
            type: "number",
            min: 0,
            max: 100,
            default: 5,
            hint: "3 次待删数的变异系数不超它才删",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_full_sync_remove_unless_strm),
          },
          {
            key: "strm_increment_sync_remove_unless_strm",
            label: "增量后清理无效 STRM",
            type: "switch",
            default: false,
            hint: "增量补齐后按对删掉本地有、网盘目录对里无的 .strm",
            detail: "定时任务里默认不开，自动删风险大；与全量同款阈值+稳定性保护。",
            cols: 4,
            show: enabled("strm_generate_enabled"),
          },
          {
            key: "strm_increment_sync_remove_unless_dir",
            label: "增量顺带删空目录",
            type: "switch",
            default: false,
            hint: "删 .strm 后被掏空的父目录一并删掉（只到该对本地根）",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_increment_sync_remove_unless_strm),
          },
          {
            key: "strm_increment_sync_remove_unless_file",
            label: "增量顺带删关联文件",
            type: "switch",
            default: false,
            hint: "删 .strm 时顺带删同主干 .nfo/.jpg",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_increment_sync_remove_unless_strm),
          },
          {
            key: "strm_increment_sync_remove_unless_max_threshold",
            label: "增量删除占比阈值（%）",
            type: "number",
            min: 0,
            max: 100,
            default: 10,
            hint: "待删占比超它就先不删，攒数据看稳定性",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_increment_sync_remove_unless_strm),
          },
          {
            key: "strm_increment_sync_remove_unless_stable_threshold",
            label: "增量稳定阈值（%）",
            type: "number",
            min: 0,
            max: 100,
            default: 5,
            hint: "3 次待删数的变异系数不超它才删",
            cols: 4,
            show: (config) =>
              Boolean(config.strm_generate_enabled) &&
              Boolean(config.strm_increment_sync_remove_unless_strm),
          },
        ],
      },
    ],
  };
}
