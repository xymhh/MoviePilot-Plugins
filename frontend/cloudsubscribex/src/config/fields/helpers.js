export const enabled = (key) => (config) => Boolean(config[key]);

export function createCloudDriveItems(options) {
  return Array.isArray(options?.cloudDrives) ? options.cloudDrives : [];
}

// 3.9.1：复刻原型搜索顺序 12 行（见后端 search/types.py 的
// RESOURCE_TYPE_ORDER，顺序即优先级；默认开启其中 6 个，见
// DEFAULT_ENABLED_RESOURCE_TYPES）。后端下发的 resourceTypes 目录
// 除这 12 行外还有 pikpak/torrent/cloud/share/other/unknown 等
// 尾项——前端只取这 12 行（按后端目录顺序），标题/图标仍取后端
// 下发值，不手写 mock 行；后端没下发时 SearchChannelsPage 用
// 同名静态表兜底。不再按目标网盘能力过滤——百度/UC/迅雷没有
// 对应驱动但搜索源能返回，旧过滤把顺序砍成 9 行（真机 3.8.6）。
export const PROTOTYPE_RESOURCE_TYPE_ORDER = [
  "115",
  "123",
  "quark",
  "alipan",
  "baidu",
  "uc",
  "tianyi",
  "yun139",
  "guangya",
  "xunlei",
  "magnet",
  "ed2k",
];

export const DEFAULT_ENABLED_RESOURCE_TYPES = ["115", "123", "quark", "alipan", "baidu", "magnet"];

/** 资源类型选项由后端下发（options.resourceTypes），只取原型 12 行。 */
export function createResourceTypeItems(options) {
  const catalog = Array.isArray(options?.resourceTypes) ? options.resourceTypes : [];
  const allowed = new Set(PROTOTYPE_RESOURCE_TYPE_ORDER);
  return catalog
    .filter((item) => allowed.has(item?.value))
    .map((item) => ({title: item.name, value: item.value, icon: item.icon}));
}
