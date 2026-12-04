<!-- 3.9.8：转存统计数值行。原型首页没有这张卡（审计 H-8），已从
  DashboardPage 删掉；本组件保留给其他挂载方复用（入参 stats 由
  /overview 返回，title/value/color/icon），只把 Vuetify v-icon 换成
  原型描边 SVG + 原型 .tile 同形紧凑数值行（inset 底、圆角 11px、
  hover 只换描边色，不上浮），颜色一律 csx-* token。 -->
<template>
  <div class="stats-grid" aria-label="转存统计">
    <div v-for="stat in stats" :key="stat.title" class="stat-card">
      <span class="stat-ico" v-html="ico(stat.icon)" />
      <span class="stat-label">{{ stat.title }}</span>
      <span class="stat-value">{{ stat.value }}</span>
    </div>
  </div>
</template>

<script setup>
// 原型 P 对象描边 SVG（路径一字未改）；stats.icon 可能是 mdi 名，
// 按常见映射取原型图标，未命中时退回 info，不编新图标。
const ICONS = {
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5"/><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none"/>',
  checkc: '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 12.2l2.5 2.5 4.8-5.2"/>',
  warn: '<path d="M12 4L2.8 19.5h18.4L12 4z"/><path d="M12 10v4.2"/><circle cx="12" cy="17" r="1" fill="currentColor" stroke="none"/>',
  download: '<path d="M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5"/><path d="M4 19.5h16"/>',
  cloud: '<path d="M7 18a4.5 4.5 0 1 1 .6-8.96A5.5 5.5 0 0 1 18.3 11 3.8 3.8 0 0 1 17.5 18H7z"/>',
}
const ICON_ALIASES = {
  "mdi-cloud-download-outline": "download",
  "mdi-check-circle-outline": "checkc",
  "mdi-alert-circle-outline": "warn",
  "mdi-cloud-sync-outline": "cloud",
  "mdi-chart-box-outline": "info",
}
function ico(icon) {
  const name = ICON_ALIASES[icon] || ICONS[icon] ? ICON_ALIASES[icon] || icon : "info"
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.info}</svg>`
}

defineProps({ stats: { type: Array, default: () => [] } })
</script>

<style scoped>
.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

/* 与模块 tile 同形的紧凑数值行——inset 底、圆角 11px、
   hover 只换描边色，不上浮；颜色走原型变量（.csx-scope 内解析）。 */
.stat-card {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  min-height: 44px;
  padding: 10px 12px;
  color: var(--text, var(--csx-text-primary, rgb(var(--v-theme-on-surface))));
  background: var(--inset, var(--csx-bg-inset, rgb(var(--v-theme-surface))));
  border: 1px solid transparent;
  border-radius: 11px;
}

.stat-card:hover {
  border-color: rgba(46, 184, 240, 0.5);
}

.stat-ico {
  display: inline-flex;
  flex: none;
  width: 18px;
  height: 18px;
  color: var(--ink-blue, var(--csx-blue-strong));
}

.stat-ico svg {
  width: 18px;
  height: 18px;
}

.stat-label {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  color: var(--text2, rgba(var(--v-theme-on-surface), 0.7));
  font-size: 12px;
  font-weight: 500;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stat-value {
  flex: 0 0 auto;
  color: var(--text, rgb(var(--v-theme-on-surface)));
  font-size: 1rem;
  font-weight: 650;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 600px) {
  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
}
</style>
