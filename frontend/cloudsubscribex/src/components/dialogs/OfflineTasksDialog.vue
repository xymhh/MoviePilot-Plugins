<template>
  <!-- #46 §6：离线任务入口已从 PluginWorkbench「更多」菜单移到下载页常驻
    （DownloadTab 内嵌 OfflineTasksPanel），本弹窗只留作兼容壳。 -->
  <v-dialog
    :model-value="modelValue"
    max-width="820"
    :content-class="'offline-dialog-overlay ' + dialogContentClass"
    scrollable
    @update:model-value="emit('update:modelValue', $event)">
    <OfflineTasksPanel
      :api="api"
      :plugin-id="pluginId"
      :active="modelValue"
      @close="emit('update:modelValue', false)" />
  </v-dialog>
</template>

<script setup>
import OfflineTasksPanel from "./OfflineTasksPanel.vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { dialogContentClass } = useCsxHostTheme();

const props = defineProps({
  modelValue: Boolean,
  api: {type: [Object, Function], required: true},
  pluginId: { type: String, default: "CloudSubscribeX" },
})
const emit = defineEmits(["update:modelValue"]);
</script>

<style scoped>
@media (max-width: 600px) {
  :global(.offline-dialog-overlay) {
    width: calc(100vw - 24px) !important;
    max-width: 520px !important;
    margin: 12px !important;
  }
}
</style>
