<!-- 3.8.0：115STRM 式毛玻璃窗口壳（复刻原型）。
  结构照 115STRM 的 .csx-window：顶部 aurora 光晕 → 顶栏（圆角图标 +
  标题 + 徽标 + 副标题；右侧操作区）→ 内容区 → 底部 Dock（slot footer）。
  样式全部来自 styles/csx-theme.css（.csx-window / .csx-aurora /
  .csx-window-header / .csx-header-brand / .csx-window-body /
  .csx-window-footer），本文件只补少量布局，不新增全局选择器。 -->
<template>
  <div ref="windowRef" class="csx-scope csx-window">
    <div class="csx-aurora" aria-hidden="true" />
    <header class="csx-window-header">
      <div class="csx-header-brand">
        <span class="csx-squircle-icon">
          <v-icon :icon="icon" size="21" />
        </span>
        <div class="csx-header-titles">
          <div class="csx-header-title">
            <span>{{ title }}</span>
            <span v-if="enabled" class="csx-badge csx-badge--green">
              <span class="csx-badge-dot" />
              已启用
            </span>
            <span v-if="taskRunning" class="csx-badge csx-badge--blue">
              <span class="csx-badge-dot" />
              任务运行中
            </span>
          </div>
          <div v-if="subtitle" class="csx-header-subtitle">{{ subtitle }}</div>
        </div>
      </div>
      <div class="csx-window-header-actions">
        <slot name="actions" />
        <button
          v-if="onClose"
          type="button"
          class="csx-btn csx-btn--ghost csx-btn--icon"
          aria-label="关闭"
          @click="onClose">
          <v-icon size="18" icon="mdi-close" />
        </button>
      </div>
    </header>
    <div ref="bodyRef" class="csx-window-body">
      <slot />
    </div>
    <footer v-if="$slots.footer" class="csx-window-footer">
      <slot name="footer" />
    </footer>
  </div>
</template>

<script setup>
import { ref } from "vue"
import { useCsxHostTheme } from "../composables/useCsxHostTheme.js"

const props = defineProps({
  title: { type: String, default: "网盘订阅助手" },
  subtitle: { type: String, default: "" },
  icon: { type: String, default: "mdi-cloud-sync-outline" },
  enabled: { type: Boolean, default: true },
  taskRunning: { type: Boolean, default: false },
  onClose: { type: Function, default: null },
  // 3.8.5：父级入口把宿主官方 SDK v1 经 :host-sdk 传下来；主题同步改走
  // SDK 的 environment 能力。不传时靠 inject('moviepilot:sdk')。
  hostSdk: { type: Object, default: null },
})

// 3.8.3：宿主主题同步——三重信号（Vuetify useTheme() / html[data-theme]
// / v-theme--dark 类）变化时把 data-csx-theme / data-csx-transparent
// 写到窗口根元素上，主题的暗色/透明覆盖才能生效（联邦 CSS 过滤会删掉
// `html[...]` 开头的选择器，不能直接依赖它）。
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
.csx-window-header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
</style>
