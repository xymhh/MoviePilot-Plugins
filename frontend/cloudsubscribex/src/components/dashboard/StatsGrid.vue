<!-- 3.4.0：上游移植——odomu 1.7.x / Lite 的 StatsGrid 原样搬入，只改本注释；
  入参 stats 由 /overview 返回（title/value/color/icon），不改逻辑。
  3.7.4：按 115STRM 视觉对照精简（D07/D10/D12/D16/D17）——删渐变卡、
  流光条、hover 上浮、图标放大与入场动画；改成与模块 tile 同形的紧凑
  数值行（图标 18px 单色 primary + 标签 12px + 数值 1rem/650），窄屏
  不再隐藏「成功」「失败」，四项全留；后端下发的 color 不再用于着色。 -->
<template>
  <div class="stats-grid" aria-label="转存统计">
    <div v-for="stat in stats" :key="stat.title" class="stat-card">
      <v-icon :icon="stat.icon" size="18" color="primary" class="flex-shrink-0" />
      <span class="stat-label">{{ stat.title }}</span>
      <span class="stat-value">{{ stat.value }}</span>
    </div>
  </div>
</template>

<script setup>
defineProps({ stats: { type: Array, default: () => [] } })
</script>

<style scoped>
.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

/* 3.8.1：与模块 tile 同形的紧凑数值行——inset 底、圆角 11px、
   hover 只换描边色，不上浮；颜色走主题 token（.csx-scope 内解析）。 */
.stat-card {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  min-height: 44px;
  padding: 10px 12px;
  color: var(--csx-text-primary, rgb(var(--v-theme-on-surface)));
  background: var(--csx-bg-inset, rgb(var(--v-theme-surface)));
  border: 1px solid transparent;
  border-radius: 11px;
}

.stat-card:hover {
  border-color: rgba(46, 184, 240, 0.5);
}

.stat-label {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  color: rgba(var(--v-theme-on-surface), 0.7);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stat-value {
  flex: 0 0 auto;
  color: rgb(var(--v-theme-on-surface));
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
