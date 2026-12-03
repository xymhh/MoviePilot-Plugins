<!-- 3.8.1 首页重构：八格导航卡（复刻原型“功能配置概览”）。
  双层卡（AppleBentoCard：外层 tray + 内层 card）+ .csx-tiles 网格；
  每格是 .csx-tile（图标 + 名称 + 状态徽章），点按进对应页签。
  徽章是真实启用状态（父组件按单模块开关计数下发 enabled 布尔）：
  绿“已启用” / 中性“未启用”；数据未到时显示中性“加载中”，
  加载完成后必为真实状态，绝不渲染“—”占位（3.8.0 线上缺陷）。
  卡头徽章蓝“已启用 n / 8”（未就绪时不渲染，不先给偏小的数）。
  图标色按原型：前 5 格蓝、网盘驱动粉、渠道管理蓝、签到服务琥珀。 -->
<template>
  <AppleBentoCard title="功能配置概览" icon="mdi-view-grid-outline" class="csx-span12">
    <template #badge>
      <span v-if="enabledCount !== null && enabledCount !== undefined" class="csx-badge csx-badge--blue">
        <span class="csx-badge-dot" />
        已启用 {{ enabledCount }} / {{ items.length }}
      </span>
    </template>
    <div class="csx-tiles">
      <component
        :is="item.href ? 'a' : 'button'"
        v-for="item in items"
        :key="item.value"
        :href="item.href || undefined"
        type="button"
        class="csx-tile"
        @click="emit('navigate', item.value)">
        <span :class="['csx-ti', tileToneClass(item.value)]">
          <v-icon :icon="item.icon" size="18" />
        </span>
        <span class="csx-tn">{{ item.title }}</span>
        <span :class="['csx-badge', statusBadgeClass(item.enabled)]">
          <span class="csx-badge-dot" />
          {{ statusText(item.enabled) }}
        </span>
      </component>
    </div>
  </AppleBentoCard>
</template>

<script setup>
import AppleBentoCard from "../ui/AppleBentoCard.vue";

defineProps({
  // [{value, title, icon, href, enabled}]，enabled 为该模块是否已启用
  //（父组件按单模块开关计数下发：页签分组里至少一个开关开即 true；
  // 未就绪时为 null，本组件渲染中性“加载中”，不先给错误的"未启用"，
  // 更不渲染“—”占位）。
  items: { type: Array, default: () => [] },
  // 3.7.5：已启用模块数（null/undefined 时不渲染 chip，见 DashboardPage.enabledModuleCount）。
  enabledCount: { type: Number, default: null },
});
const emit = defineEmits(["navigate"]);

// 原型图标色：前 5 格蓝、网盘驱动粉、渠道管理蓝、签到服务琥珀。
function tileToneClass(value) {
  if (value === "drive") return "csx-ti--pink";
  if (value === "checkin") return "csx-ti--amber";
  return "csx-ti--blue";
}

function statusText(enabled) {
  if (enabled === null || enabled === undefined) return "加载中";
  return enabled ? "已启用" : "未启用";
}

function statusBadgeClass(enabled) {
  if (enabled === null || enabled === undefined) return "csx-badge--neutral";
  return enabled ? "csx-badge--green" : "csx-badge--neutral";
}
</script>

<style scoped>
/* 3.8.1：卡片与网格样式全在主题（.csx-bezel/.csx-tiles/.csx-tile/
   .csx-badge）；本文件不写 scoped 视觉样式，避免两处口径漂移。 */
</style>
