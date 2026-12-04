<!-- 3.9.8：离线任务弹窗壳——复刻原型弹层形态（.overlay/.sheet.wide），
  不再用 v-dialog。离线任务入口已从 PluginWorkbench「更多」菜单移到
  下载页常驻（DownloadTab 内嵌 OfflineTasksPanel），本弹窗只留作
  兼容壳。props/emits 不变。 -->
<template>
  <Teleport to="body">
    <div
      v-if="modelValue"
      class="overlay csx-scope offline-dialog-overlay"
      :data-csx-theme="themeMode"
      @click.self="emit('update:modelValue', false)">
      <div class="sheet wide" role="dialog" aria-modal="true">
        <div class="sheet-body offline-dialog-body">
          <OfflineTasksPanel
            :api="api"
            :plugin-id="pluginId"
            :active="modelValue"
            @close="emit('update:modelValue', false)" />
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import OfflineTasksPanel from "./OfflineTasksPanel.vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { themeMode } = useCsxHostTheme();

const props = defineProps({
  modelValue: Boolean,
  api: {type: [Object, Function], required: true},
  pluginId: { type: String, default: "CloudSubscribeX" },
})
const emit = defineEmits(["update:modelValue"]);
</script>

<style scoped>
.offline-dialog-body {
  padding: 12px;
}

@media (max-width: 600px) {
  .offline-dialog-overlay {
    padding: 12px;
  }
}
</style>
