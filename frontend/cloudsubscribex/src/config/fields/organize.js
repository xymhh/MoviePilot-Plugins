/** 115 网盘整理台：扫描预览 + 批量重命名/移动，不删除文件。 */
export function createOrganizeSection() {
  return {
    value: "organize",
    title: "网盘整理",
    icon: "mdi-folder-move-outline",
    groups: [
      {
        // 3.9.6 P0-9：整理总开关（原型第一组）。后端键 organize_enabled
        // 默认 True（config.get 兜底；core/config.py 默认值由另一组统一加）。
        title: "网盘整理",
        icon: "mdi-folder-move-outline",
        hint: "整理总开关：关时定时整理不跑，手动整理也会被拒绝",
        fields: [
          {
            key: "organize_enabled",
            label: "启用网盘整理",
            type: "switch",
            default: true,
            hint: "把待整理目录里的文件按识别结果归入媒体库",
            cols: 12,
          },
        ],
      },
      {
        title: "整理范围",
        icon: "mdi-folder-search-outline",
        hint: "扫描只读；执行时只重命名和移动，不删除网盘文件",
        detail: "目标路径复用当前媒体库分类与重命名模板。手动整理时在整理台页面上现选源目录。",
        fields: [
          {
            key: "organize_max_files",
            label: "单次最多视频数",
            type: "number",
            default: 500,
            min: 1,
            max: 5000,
            suffix: "个",
            hint: "达到上限后只处理已扫描部分，防止大库扫描过久",
            cols: 4,
          },
          {
            key: "organize_max_depth",
            label: "最大递归深度",
            type: "number",
            default: 8,
            min: 1,
            max: 20,
            suffix: "层",
            hint: "源目录下的层级；一般 5-8 足够",
            cols: 4,
          },
          {
            key: "organize_include_subtitles",
            label: "随视频搬字幕",
            type: "switch",
            default: true,
            hint: "同目录、同季集或同文件名的字幕跟视频一起改名并移动",
            cols: 4,
          },
          {
            key: "organize_conflict_policy",
            label: "目标同名文件",
            type: "select",
            default: "skip",
            options: [
              {title: "跳过（推荐）", value: "skip"},
              {title: "自动加 (2) 后缀", value: "suffix"},
            ],
            hint: "绝不覆盖或删除目标端已有文件；视频被跳过时，对应字幕也跳过",
            cols: 12,
          },
        ],
      },
      {
        title: "定时整理",
        icon: "mdi-calendar-clock-outline",
        hint: "开启后按间隔跑定时整理",
        detail: "手动整理仍可在整理台页面上现选源目录。",
        fields: [
          {
            key: "organize_schedule_enabled",
            label: "启用定时整理",
            type: "switch",
            default: false,
            cols: 4,
          },
          {
            // 3.8.0：定时从固定时间点改成间隔模式（默认 24 小时，
            // 与旧每天一次对等）；新键 organize_schedule_interval_hours
            // 由后端接线，旧 organize_schedule_cron 保留定义、不再参与调度。
            key: "organize_schedule_interval_hours",
            label: "执行间隔",
            type: "number",
            default: 24,
            min: 1,
            max: 168,
            suffix: "小时",
            hint: "默认 24 小时；修改后需保存并重启插件生效",
            cols: 4,
            // 3.9.3：常渲染、开关关时禁用（与整理台 OrganizeWorkbench
            // 的 :disabled 行为一致）。不要改回 show: enabled(...)——
            // 开关关（Howard 现存值就是未勾选）时字段会直接消失，
            // 真机就看不到 24 小时。只改本字段的渲染条件。
            disabled: (config) => !config.organize_schedule_enabled,
          },
          {
            key: "organize_schedule_auto_execute",
            label: "扫描后自动执行",
            type: "switch",
            default: true,
            // #13 已核实（3.8.0 后端）：控制定时扫描后是否立即执行。
            hint: "开：扫完立即执行；关：只扫描预览",
            detail: "定时扫描后是否立即执行已就绪的分组；关时只出扫描预览，需手动执行。",
            cols: 4,
            // 3.9.6 P0-8：常渲染、开关关时禁用（与间隔字段 3.9.3 同款做法）。
            // 原 show: enabled(...) 会让定时开关关时（Howard 现存值就是
            // 未勾选）两开关直接消失，工作台就仍看不到它们。
            disabled: (config) => !config.organize_schedule_enabled,
          },
          {
            key: "organize_schedule_notify",
            label: "完成后通知",
            type: "switch",
            default: true,
            hint: "定时任务结束后发送成功/跳过/失败汇总",
            cols: 12,
            // 3.9.6 P0-8：同上，常渲染、开关关时禁用，不要改回 show。
            disabled: (config) => !config.organize_schedule_enabled,
          },
        ],
      },
    ],
  };
}
