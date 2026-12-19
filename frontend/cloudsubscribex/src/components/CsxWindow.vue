<!-- 3.9.8：首页/工作台壳按复刻原型重写（移植规格 §2.1/§2.2 H-1/H-7）。
  结构照原型 #view-home：.window（玻璃 + ::before 120px 蓝粉渐变顶光，
  样式在 styles/csx-prototype.css）→ header.topbar（.app-ico 云图标 +
  h1 标题 + 绿徽章“已启用” + .sub 副标题；右侧 actions slot + 关闭 ×）
  → 内容区（.csx-window-body，唯一滚动区）→ footer.dock（#footer slot，
  单行横向滚动，样式即原型 .dock）。
  与原型的两处有意偏差（宿主适配，非原型缺失）：
  - .window 的演示尺寸（width min(1280px,100vw-24px) / height 85vh）不
    直接适用宿主弹窗/整页挂载：窗壳固定高度（桌面 85vh / 手机
    100dvh、flex:none）由 styles 文件统一给（3.9.10 C lane），本文件
    不再用 scoped 样式写死 width/height:100% 去覆盖它；挂载根高度
    仍由 AppPage/AppPageDashboard 的 calc(100dvh-64px/48px) 给。
    玻璃、圆角 22px、阴影、顶光全部保留原型值。
  - 顶栏只有“已启用”徽章：原型 H-1 如此，3.9.7 的“任务运行中”蓝徽章是
    线上多余项，已删（taskRunning prop 同步删除；运行态仍在系统状态卡
    与进行中任务里可见）。图标不再走 Vuetify v-icon / mdi，改用原型
    P 对象逐字照抄的描边 SVG（cloud / x），避免图标库口径漂移。
  主题：useCsxHostTheme 走 SDK environment 快照 + subscribe，把
  light/dark 映射到原型变量上（内联写到本根元素，弹层开着切主题也
  原地跟上；见该 composable 的 3.9.8 注释）。 -->
<template>
  <div ref="windowRef" class="csx-scope window">
    <header class="topbar">
      <div class="app-ico" v-html="ico('cloud')" />
      <div class="titles">
        <h1>
          <span class="csx-title-text">{{ title }}</span>
          <span v-if="enabled" class="badge green">已启用</span>
        </h1>
        <div v-if="subtitle" class="sub">{{ subtitle }}</div>
      </div>
      <div class="actions">
        <slot name="actions" />
        <button
          v-if="onClose"
          type="button"
          class="btn ghost icon"
          aria-label="关闭"
          @click="onClose"
          v-html="ico('x')" />
      </div>
    </header>
    <div ref="bodyRef" class="csx-window-body scroll">
      <slot />
    </div>
    <footer v-if="$slots.footer" class="dock">
      <slot name="footer" />
    </footer>
  </div>
</template>

<script setup>
import { ref } from "vue"
import { useCsxHostTheme } from "../composables/useCsxHostTheme.js"

// 原型 P 对象（csx-fu-ke-yuan-xing.html）描边 SVG，路径一字未改；
// 本壳只用 cloud（顶栏图标）与 x（关闭按钮）。
const ICONS = {
  cloud: '<path d="M7 18a4.5 4.5 0 1 1 .6-8.96A5.5 5.5 0 0 1 18.3 11 3.8 3.8 0 0 1 17.5 18H7z"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
}
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`
}

const props = defineProps({
  title: { type: String, default: "网盘订阅助手" },
  subtitle: { type: String, default: "" },
  enabled: { type: Boolean, default: true },
  onClose: { type: Function, default: null },
  // 3.8.5：父级入口把宿主官方 SDK v1 经 :host-sdk 传下来；主题同步改走
  // SDK 的 environment 能力。不传时靠 inject('moviepilot:sdk')。
  hostSdk: { type: Object, default: null },
})

// 3.8.5：信号源改为官方 SDK v1 environment（见 useCsxHostTheme.js），
// 三重信号只在 SDK 不可用时作 fallback；显式 hostSdk 优先于 inject。
const windowRef = ref(null)
useCsxHostTheme(windowRef, props.hostSdk)

// 3.8.0：.csx-window-body 是窗口唯一的实际滚动区（.workspace-body
// 在它里面按内容高度撑开、不内滚）；页签切换滚回顶部走这里。
const bodyRef = ref(null)
function scrollBodyToTop() {
  if (bodyRef.value) bodyRef.value.scrollTop = 0
}
defineExpose({ scrollBodyToTop })
</script>

<style scoped>
/* 3.9.10：窗壳尺寸不再由本文件 scoped 样式定——原型 .window
   （styles/csx-prototype.css）与宿主适配的固定高度（桌面 85vh /
   手机 100dvh、flex:none）由 styles 文件统一给；本文件此前写死
   的 width/height:100% 会以 scoped 特异度压住 styles 的规则，
   把 C lane 的固定高度堵死，故删掉，只留 min-width:0（3.9.9：
   宿主弹窗内容盒比视口窄时，窗壳不得被内容最小宽顶宽，否则顶栏
   / Dock 的可见宽失真、Dock 横向滚动触发不了）。玻璃、圆角 22px、
   阴影、::before 顶光全部留在原型 CSS 的值上不动。 */
.window {
  /* 3.9.9：宿主弹窗内容盒比视口窄时，窗壳不得被内容最小宽顶宽——
     顶栏/Dock 的可见宽以此为准，否则 Dock 滚动触发不了、末尾按钮
     落在视口外被裁（手机 886×1920 复现 (4)）。 */
  min-width: 0;
}

@media (max-width: 700px) {
  /* MP 的共享 .csx-scope .topbar .actions 会在手机档把操作区
     flex-basis:100% 换到第二行；这会让首页标题组与操作区不再顶端对齐，
     也会让徽章的纵向布局被共享规则间接挤坏。首页和配置页统一覆盖：
     顶栏保持一行，标题组内部再把徽章放到标题正下方。 */
  .topbar {
    flex-wrap: nowrap;
    align-items: flex-start;
  }

  .titles h1 {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    justify-items: start;
    gap: 4px;
  }

  .titles h1 .csx-title-text {
    max-width: 100%;
  }

  .titles h1 .badge {
    flex: 0 0 auto;
    width: fit-content;
    max-width: 100%;
    margin-left: 0;
  }

  .topbar .actions {
    flex: 0 0 auto;
    margin-left: auto;
    justify-content: flex-end;
    flex-wrap: nowrap;
    align-self: flex-start;
  }
}

/* 原型 .dock 的按钮不换行：footer slot 里的按钮在 390px 窄屏下也不
   被压扁，超宽部分横向滚动（原型 .dock 自带 overflow-x:auto；
   这里只补按钮不收缩，与 3.9.5 的修复同一口径）。 */
.dock > button {
  flex-shrink: 0;
}
</style>
