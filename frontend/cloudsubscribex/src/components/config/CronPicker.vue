<template>
  <div class="cron-picker">
    <button
      type="button"
      class="field cron-trigger"
      :disabled="disabled"
      :title="modelValue || '* * * * *'"
      @click="toggle">
      <span class="mono cron-value">{{ modelValue || "* * * * *" }}</span>
      <span class="cron-hint">点选</span>
    </button>

    <div
      v-if="open"
      class="cron-panel csx-scope"
      :data-csx-theme="themeMode"
      @click.stop>
      <div class="cron-panel-head">
        <h3>定时执行</h3>
        <span class="cron-panel-sub">点选生成 5 位 cron 表达式</span>
        <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="close">✕</button>
      </div>
      <div class="cron-panel-body">
        <CronVuetify
          v-model="draft"
          locale="zh-cn"
          :chip-props="{ color: 'success' }" />
      </div>
      <div class="cron-panel-foot">
        <code class="mono cron-preview">{{ draft || "* * * * *" }}</code>
        <span class="spacer" />
        <button type="button" class="btn subtle sm" @click="close">取消</button>
        <button type="button" class="btn primary sm" @click="apply">确定</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, watch } from "vue"
import { CronVuetify } from "@vue-js-cron/vuetify"
import "@vue-js-cron/vuetify/dist/vuetify.css"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

const props = defineProps({
  modelValue: { type: String, default: "* * * * *" },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(["update:modelValue"])
const { themeMode } = useCsxHostTheme()

const open = ref(false)
const draft = ref(props.modelValue || "* * * * *")

function toggle() {
  if (open.value) {
    close()
    return
  }
  draft.value = props.modelValue || "* * * * *"
  open.value = true
}

function close() {
  open.value = false
}

function apply() {
  emit("update:modelValue", draft.value || "* * * * *")
  close()
}

watch(
  () => props.modelValue,
  (value) => {
    if (!open.value) draft.value = value || "* * * * *"
  },
)
</script>

<style scoped>
.cron-picker { width: 100%; }
.cron-trigger {
  display: flex;
  align-items: center;
  gap: 8px;
  text-align: left;
  cursor: pointer;
}
.cron-trigger:disabled { opacity: .5; cursor: not-allowed; }
.cron-value {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cron-hint {
  flex: none;
  font-size: .72rem;
  color: var(--text3);
  border: 1px solid var(--hair);
  border-radius: 999px;
  padding: 1px 7px;
}
/* 内联展开，不盖全屏、不参与 z-index 竞争：CronVuetify 的 v-menu
   会 teleport 到 body（宿主 z-index 更高），点胶囊下拉不会再被面板
   挡住/误关（2026-12-08 第 4 项）。 */
.cron-panel {
  position: relative;
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  max-height: 72dvh;
  background: var(--card);
  color: var(--text);
  border: 1px solid var(--hair2);
  border-radius: 14px;
  box-shadow: 0 18px 44px -18px rgba(15, 23, 42, .35);
  overflow: hidden;
}
.cron-panel-head {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 12px 14px 10px;
  background: linear-gradient(90deg, rgba(91,207,250,.13), rgba(245,171,185,.13));
  border-bottom: 1px solid var(--hair2);
}
.cron-panel-head h3 { margin: 0; font-size: .9rem; font-weight: 640; }
.cron-panel-sub {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: .74rem;
  color: var(--text3);
}
.cron-panel-body { overflow: auto; padding: 10px 14px; }
.cron-panel-foot {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-top: 1px solid var(--hair2);
  background: var(--glass);
}
.cron-preview {
  font-size: .78rem;
  color: var(--text2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
