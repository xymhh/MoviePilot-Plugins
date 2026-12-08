<template>
  <div class="cron-picker">
    <button
      type="button"
      class="field cron-trigger"
      :disabled="disabled"
      :title="modelValue || '* * * * *'"
      @click="open = true">
      <span class="mono cron-value">{{ modelValue || "* * * * *" }}</span>
      <span class="cron-hint">点选</span>
    </button>

    <Teleport to="body">
      <div
        v-if="open"
        class="overlay csx-scope"
        :data-csx-theme="themeMode"
        @click.self="open = false">
        <div class="sheet wide cron-sheet" role="dialog" aria-modal="true">
          <div class="sheet-head">
            <h3>定时执行</h3>
            <span class="sheet-sub">点选生成 5 位 cron 表达式</span>
            <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="open = false">✕</button>
          </div>
          <div class="sheet-body cron-body">
            <CronVuetify
              v-model="draft"
              locale="zh-cn"
              :chip-props="{ color: 'success' }" />
          </div>
          <div class="sheet-foot">
            <code class="mono cron-preview">{{ draft || "* * * * *" }}</code>
            <span class="spacer" />
            <button type="button" class="btn subtle sm" @click="open = false">取消</button>
            <button type="button" class="btn primary sm" @click="apply">确定</button>
          </div>
        </div>
      </div>
    </Teleport>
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

watch(
  () => props.modelValue,
  (value) => {
    if (!open.value) draft.value = value || "* * * * *"
  },
)

function apply() {
  emit("update:modelValue", draft.value || "* * * * *")
  open.value = false
}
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
.cron-sheet { max-width: min(760px, 100%); }
.cron-body { overflow: auto; }
.cron-preview {
  font-size: .78rem;
  color: var(--text2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
