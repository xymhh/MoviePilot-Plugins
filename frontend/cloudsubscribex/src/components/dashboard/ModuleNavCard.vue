<!-- 3.9.8 首页重构：八格导航卡（复刻原型 §2.2 H-4“功能配置概览”）。
  原型结构：.card.span12 > .card-in > .card-head（grid 图标 + “功能配置
  概览”+ 蓝徽章“已启用 n / 8”）> .card-body > .tiles（repeat(auto-fill,
  minmax(195px,1fr))，≤599px 2 列、≤370px 1 列，断点在原型 CSS 里）>
  8 个 .tile（18px 图标 + 名称 + 绿徽章“已启用”）。顺序与图标色按
  原型 TILES：网盘搜索 search/蓝、订阅管理 rss/蓝、下载管理 download/蓝、
  网盘整理 folder/蓝、STRM生成 film/蓝、网盘驱动 drive/粉、渠道管理
  send/蓝、签到服务 checkc/琥珀。
  徽章是真实启用状态（父组件按单模块开关计数下发 enabled 布尔）：
  绿“已启用” / 中性“未启用”；数据未到时显示中性“加载中”，加载完成
  后必为真实状态，绝不渲染“—”占位。卡头徽章蓝“已启用 n / 8”
  （未就绪时不渲染，不先给偏小的数）。
  点按目标按原型：8 格进配置中心对应子页（审计 H7：线上格子切工作台
  页签是错的）——本组件只发 navigate(item.value)，由 DashboardPage
  按 TILES 的 sec|page 映射成 open-config 目标。图标改原型 P 对象
  描边 SVG，不再用 v-icon / mdi。 -->
<template>
  <div class="card span12">
    <div class="card-in">
      <div class="card-head">
        <span class="ci" v-html="ico('grid')" />
        <h2>功能配置概览</h2>
        <span v-if="enabledCount !== null && enabledCount !== undefined" class="badge blue">
          已启用 {{ enabledCount }} / {{ items.length }}
        </span>
      </div>
      <div class="card-body">
        <div class="tiles">
          <button
            v-for="item in items"
            :key="item.value"
            type="button"
            class="tile"
            @click="emit('navigate', item.value)">
            <span :class="['ti', tileToneClass(item.value)]" v-html="ico(tileIcon(item.value))" />
            <span class="tn">{{ item.title }}</span>
            <span :class="['badge', statusBadgeClass(item.enabled)]">{{ statusText(item.enabled) }}</span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
// 原型 P 对象描边 SVG，路径一字未改；本卡只用 TILES 的 8 个图标 + grid。
const ICONS = {
  grid: '<rect x="4" y="4" width="7" height="7" rx="2"/><rect x="13" y="4" width="7" height="7" rx="2"/><rect x="4" y="13" width="7" height="7" rx="2"/><rect x="13" y="13" width="7" height="7" rx="2"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
  rss: '<path d="M5 11a8 8 0 0 1 8 8M5 4a15 15 0 0 1 15 15"/><circle cx="6" cy="18" r="1.4" fill="currentColor" stroke="none"/>',
  download: '<path d="M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5"/><path d="M4 19.5h16"/>',
  folder: '<path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11z"/>',
  film: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M4 9h16M4 15h16M9 4v16M15 4v16"/>',
  drive: '<rect x="3.5" y="5" width="17" height="14" rx="3"/><circle cx="16.8" cy="15.5" r="1.3" fill="currentColor" stroke="none"/><path d="M7 9.5h6"/>',
  send: '<path d="M20 4L10.5 13.5M20 4l-6.8 16-2.7-6.5L4 10.8 20 4z"/>',
  checkc: '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 12.2l2.5 2.5 4.8-5.2"/>',
}
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`
}

defineProps({
  // [{value, title, icon, enabled}]，enabled 为该模块是否已启用
  //（父组件按单模块开关计数下发：页签分组里至少一个开关开即 true；
  // 未就绪时为 null，本组件渲染中性“加载中”，不先给错误的"未启用"，
  // 更不渲染“—”占位）。icon 字段保留（旧调用方传 mdi 名），渲染
  // 一律按原型 TILES 的图标映射，不再用 mdi。
  items: { type: Array, default: () => [] },
  // 3.7.5：已启用模块数（null/undefined 时不渲染 chip，见 DashboardPage.enabledModuleCount）。
  enabledCount: { type: Number, default: null },
});
const emit = defineEmits(["navigate"]);

// 原型 TILES 的图标：value → 原型 icon 名。
const TILE_ICONS = {
  search: "search",
  subscribe: "rss",
  download: "download",
  organize: "folder",
  strm: "film",
  drive: "drive",
  channels: "send",
  checkin: "checkc",
};
function tileIcon(value) {
  return TILE_ICONS[value] || "grid";
}

// 原型图标色：前 5 格蓝、网盘驱动粉、渠道管理蓝、签到服务琥珀。
function tileToneClass(value) {
  if (value === "drive") return "c-pink";
  if (value === "checkin") return "c-amber";
  return "c-blue";
}

function statusText(enabled) {
  if (enabled === null || enabled === undefined) return "加载中";
  return enabled ? "已启用" : "未启用";
}

function statusBadgeClass(enabled) {
  if (enabled === null || enabled === undefined) return "neutral";
  return enabled ? "green" : "neutral";
}
</script>
