<!-- 3.9.8：体检弹窗壳——复刻原型弹层形态（.overlay/.sheet.wide +
  .sheet-foot），不再用 v-dialog/v-card。体检入口已从 PluginWorkbench
  「更多」菜单移到网盘驱动页卡片（DriveTab 内嵌 DoctorPanel），
  本弹窗只留作兼容壳，不再有调用方。props/emits 不变。 -->
<template>
  <Teleport to="body">
    <div
      v-if="modelValue"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="emit('update:modelValue', false)">
      <div class="sheet wide" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <h3>智能体检</h3>
          <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="emit('update:modelValue', false)">✕</button>
        </div>
        <div class="sheet-body doctor-dialog-body">
          <DoctorPanel :api="api" :plugin-id="pluginId" :auto-run="modelValue" />
        </div>
        <div class="sheet-foot">
          <span class="spacer" />
          <button type="button" class="btn tonal sm" @click="emit('update:modelValue', false)">关闭</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import DoctorPanel from "./DoctorPanel.vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { themeMode } = useCsxHostTheme();

const props = defineProps({
  modelValue: Boolean,
  api: {type: [Object, Function], required: true},
  pluginId: { type: String, default: "CloudSubscribeX" },
});
const emit = defineEmits(["update:modelValue"]);
</script>

<style scoped>
.doctor-dialog-body {
  padding-top: 8px;
}
</style>
