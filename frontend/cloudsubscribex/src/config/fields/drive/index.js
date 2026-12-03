import { DRIVE_STATIC_GROUPS } from "./static.js"

export function createDriveSection(options = {}) {
  const dynamicSchemas = Array.isArray(options.driverSchemas) ? options.driverSchemas : []

  // 3.8.0：后端下发动态驱动 schema 时以它为准（definition.py 的
  // “网盘驱动”组，含上面 17 项）；未下发时用手填的静态兜底
  // （DRIVE_STATIC_GROUPS，30 项，见 static.js），避免驱动页空白。
  // 两路互斥，同一 key 只出现一次。
  if (dynamicSchemas.length) {
    return {
      value: "drive",
      title: "网盘配置",
      icon: "mdi-cloud-cog-outline",
      subtabs: dynamicSchemas.map((s) => s.subtab).filter(Boolean),
      groups: dynamicSchemas.flatMap((s) => (Array.isArray(s.groups) ? s.groups : [])),
    }
  }
  return {
    value: "drive",
    title: "网盘配置",
    icon: "mdi-cloud-cog-outline",
    subtabs: [{ value: "115", title: "115", icon: "mdi-cloud-outline" }],
    groups: DRIVE_STATIC_GROUPS,
  }
}
