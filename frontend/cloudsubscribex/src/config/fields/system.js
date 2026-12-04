/** 系统配置新增字段（3.9.7 P1-11）与驱动测试按钮字段（P1-15）。
 *
 * 定义只落在这里、挂载点由 fields.js / tabFields.js 按 key 挑：
 * - 存储模块 / 高级配置组进系统配置（数据增强 / 高级配置子页）；
 * - 驱动测试组进网盘管理（驱动子页）。不放在 drive/static.js——
 *   后端下发动态驱动 schema 时静态兜底不渲染，放那里会丢字段。
 * 按钮类字段（doctor / diagnostic-export）没有可保存的值，只借
 * key 占位（与 strm_full_scan_now 同款伪键），见 ConfigSection 的
 * NON_VALUE_FIELD_TYPES。
 */
export function createSystemSection() {
  return {
    value: "system",
    title: "系统配置",
    icon: "mdi-cog-transfer-outline",
    groups: [
      {
        title: "存储模块",
        icon: "mdi-database-outline",
        hint: "选择 115 存储实现",
        fields: [
          {
            key: "storage_module",
            label: "存储模块选择",
            type: "select",
            default: "plus",
            items: [
              {title: "115网盘 u115", value: "u115"},
              {title: "115网盘Plus", value: "plus"},
            ],
            hint: "Plus 用插件 Cookie（默认）；u115 走 MP 自带存储",
            cols: 12,
          },
        ],
      },
      {
        title: "高级配置",
        icon: "mdi-tune-vertical",
        fields: [
          {
            key: "log_level",
            label: "日志级别",
            type: "select",
            default: "INFO",
            items: ["DEBUG", "INFO", "WARNING", "ERROR"],
            hint: "插件日志级别（默认 INFO）",
            cols: 12,
          },
          {
            key: "doctor_run",
            label: "开始体检",
            type: "doctor",
            color: "pink",
            icon: "mdi-heart-pulse",
            hint: "检查驱动、队列与目录配置",
            cols: 6,
          },
          {
            key: "diagnostic_export",
            label: "导出诊断包",
            type: "diagnostic-export",
            endpoint: "plugin/CloudSubscribeX/diagnostic/export",
            icon: "mdi-download",
            hint: "打包日志与配置快照便于排查",
            cols: 6,
          },
        ],
      },
      {
        title: "驱动测试",
        icon: "mdi-check-circle-outline",
        fields: [
          {
            key: "drive_test",
            label: "测试驱动",
            type: "doctor",
            icon: "mdi-flask-outline",
            hint: "模拟一次连通性与读写测试",
            cols: 12,
          },
        ],
      },
    ],
  };
}
