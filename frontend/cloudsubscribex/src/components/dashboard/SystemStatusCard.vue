<!-- 3.9.8 首页重构：系统状态卡（复刻原型 §2.2 H-3）。
  原型结构：.card.span5 > .card-in > .card-head（pulse 图标 + “系统状态”）
  > .card-body.flush > 3 条 .irow.clickable（18px 图标 + 标签 + 徽章 +
  14px 右箭头 chev-r）。跳转目标按原型（审计 H5/H6 指出的线上三处错
  已改）：插件状态 → basic（配置中心基础设置）、115 客户端状态 →
  cloud|drive（网盘驱动）、任务状态 → cloud|organize（网盘整理）。
  三行全部取已有数据，不新增接口：插件状态（插件实例在运行即已启用，
  接“启用插件”开关态——父组件下发 pluginEnabled，线上曾写死 true，
  已改由 DashboardPage 从配置读）；网盘连接（ui_options 的
  account.connected，与 AccountCard 同源）；任务状态（/overview 的
  runtime）。徽章：已启用绿 / 已禁用红、已连接蓝 / 未连接红、运行中
  琥珀 / 空闲绿；加载中显示中性“加载中”。图标改原型 P 对象描边 SVG
  （pulse / power / link / clock / chev-r），不再用 v-icon / mdi。 -->
<template>
  <div class="card span5">
    <div class="card-in">
      <div class="card-head">
        <span class="ci" v-html="ico('pulse')" />
        <h2>系统状态</h2>
      </div>
      <div class="card-body flush">
        <button type="button" class="irow clickable" @click="emit('navigate', 'basic')">
          <span class="ri" v-html="ico('power')" />
          <span class="rl">插件状态</span>
          <span :class="['badge', pluginEnabled ? 'green' : 'red']">{{ pluginEnabled ? "已启用" : "已禁用" }}</span>
          <span class="chev" v-html="ico('chev-r')" />
        </button>
        <button type="button" class="irow clickable" @click="emit('navigate', 'cloud|drive')">
          <span class="ri" v-html="ico('link')" />
          <span class="rl">115 客户端状态</span>
          <span :class="['badge', driveBadgeClass]">{{ driveBadgeText }}</span>
          <span class="chev" v-html="ico('chev-r')" />
        </button>
        <button type="button" class="irow clickable" @click="emit('navigate', 'cloud|organize')">
          <span class="ri" v-html="ico('clock')" />
          <span class="rl">任务状态</span>
          <span :class="['badge', taskActive ? 'amber' : 'green']">{{ taskActive ? "运行中" : "空闲" }}</span>
          <span class="chev" v-html="ico('chev-r')" />
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from "vue"

// 原型 P 对象描边 SVG，路径一字未改。
const ICONS = {
  pulse: '<path d="M3 12h4l2.5-6 4 12 2.5-6H21"/>',
  power: '<path d="M12 3v8"/><path d="M6.3 6.5a8 8 0 1 0 11.4 0"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 1 0-5.7-5.7l-1.5 1.5"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 1 0 5.7 5.7L12.5 17"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  "chev-r": '<path d="M9 5l7 7-7 7"/>',
}
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`
}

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
  if (props.loading) return "neutral"
  return props.driveConnected ? "blue" : "red"
})
const driveBadgeText = computed(() => {
  if (props.loading) return "加载中"
  return props.driveConnected ? "已连接" : "未连接"
})
</script>

<style scoped>
/* 3.9.14：三行 > 齐平贴右——原型 .irow 是 <div>（块级占满整行，
  .rl{flex:1} 吸满剩余空间后 > 落在右缘），这里是 <button>；Chrome 下
  <button> 即使 display:flex 也按内容定宽（实测三行 228/271/216px），
  .rl{flex:1} 没有剩余空间可吸，徽章后的 > 跟着徽章走，三行不在同一右缘。
  只给这三行补 width:100%，.rl 吸满后 > 贴右齐平；光给 .chev 加
  margin-left:auto 没用（无剩余空间可推，实测无效）。只动本组件三行，
  DoctorPanel 的 div.irow 不受影响。 */
.irow {
  width: 100%;
  /* 3.9.15：标签贴左——<button> 的 UA 默认 text-align:center 会继承
    进 .rl，.rl 虽 flex:1 占满剩余宽，文字却在中间居中（Howard
    2026-12-08 截图：三行标签各居中、起止 x 对不齐）；原型是 <div>
    默认左对齐。只补这一行，徽章/箭头仍贴右。 */
  text-align: left;
}
</style>
