<!-- 3.8.1 首页重构：系统状态卡（复刻原型）。
  双层卡（AppleBentoCard，flush 体）+ 卡头“系统状态”；
  体内 3 条 .csx-irow（44px 行，18px 图标 + 标签 + 徽章 + 14px 右箭头），
  行可点击跳转：插件状态 → 配置中心、网盘连接 → 网盘驱动页、
  任务状态 → 下方进行中任务卡。
  CSX 没有 115STRM 的 get_status 端点，不新增接口，三行全部取已有数据：
  插件状态（插件实例在运行即已启用）、网盘连接（ui_options 的
  account.connected，与 AccountCard 同源）、任务状态（/overview 的
  runtime）。3.8.2：原型等高拉伸下本卡底部约 40px 空白（3.8.1 称约 60px，
  按原型实高核对：账号卡约 214px、本卡约 176px，差约 38px）；不再保留——
  .csx-bento 改 align-items: start，两卡各按内容高度贴顶，不加填充内容。 -->
<template>
  <AppleBentoCard title="系统状态" icon="mdi-pulse" flush class="csx-span5">
    <button type="button" class="csx-irow" @click="emit('navigate', 'config')">
      <v-icon :color="pluginEnabled ? 'success' : 'grey'" icon="mdi-power" size="18" />
      <span class="csx-rl">插件状态</span>
      <span :class="['csx-badge', pluginEnabled ? 'csx-badge--green' : 'csx-badge--red']">
        <span class="csx-badge-dot" />
        {{ pluginEnabled ? "已启用" : "已禁用" }}
      </span>
      <span class="csx-chev"><v-icon icon="mdi-chevron-right" size="14" /></span>
    </button>
    <button type="button" class="csx-irow" @click="emit('navigate', 'drive')">
      <v-icon :color="driveConnected ? 'success' : 'error'" icon="mdi-cloud-check-outline" size="18" />
      <span class="csx-rl">115 客户端状态</span>
      <span :class="['csx-badge', driveBadgeClass]">
        <span class="csx-badge-dot" />
        {{ driveBadgeText }}
      </span>
      <span class="csx-chev"><v-icon icon="mdi-chevron-right" size="14" /></span>
    </button>
    <button type="button" class="csx-irow" @click="emit('navigate', 'runtime')">
      <v-icon :color="taskActive ? 'warning' : 'success'" icon="mdi-play-circle-outline" size="18" />
      <span class="csx-rl">任务状态</span>
      <span :class="['csx-badge', taskActive ? 'csx-badge--amber' : 'csx-badge--green']">
        <span class="csx-badge-dot" />
        {{ taskActive ? "运行中" : "空闲" }}
      </span>
      <span class="csx-chev"><v-icon icon="mdi-chevron-right" size="14" /></span>
    </button>
  </AppleBentoCard>
</template>

<script setup>
import { computed } from "vue"
import AppleBentoCard from "../ui/AppleBentoCard.vue"

const props = defineProps({
  pluginEnabled: { type: Boolean, default: true },
  driveConnected: { type: Boolean, default: false },
  driveName: { type: String, default: "" },
  taskActive: { type: Boolean, default: false },
  taskText: { type: String, default: "" },
  loading: { type: Boolean, default: false },
})
const emit = defineEmits(["navigate"])

const driveBadgeClass = computed(() => {
  if (props.loading) return "csx-badge--neutral"
  return props.driveConnected ? "csx-badge--blue" : "csx-badge--red"
})
const driveBadgeText = computed(() => {
  if (props.loading) return "加载中"
  return props.driveConnected ? "已连接" : "未连接"
})
</script>

<style scoped>
/* 3.8.1：卡片与行样式全在主题（.csx-bezel/.csx-irow/.csx-badge）；
   本文件不写 scoped 视觉样式，避免两处口径漂移。 */
</style>
