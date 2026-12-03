<template>
  <!-- #46 §6：体检入口已从 PluginWorkbench「更多」菜单移到网盘驱动页卡片
    （DriveTab 内嵌 DoctorPanel），本弹窗只留作兼容壳，不再有调用方。 -->
  <v-dialog
    :model-value="modelValue"
    max-width="720"
    scrollable
    :content-class="'doctor-dialog-overlay ' + dialogContentClass"
    @update:model-value="emit('update:modelValue', $event)">
    <v-card class="doctor-dialog">
      <DoctorPanel :api="api" :plugin-id="pluginId" :auto-run="modelValue" />
      <v-card-actions class="doctor-actions px-4 py-2">
        <v-spacer />
        <v-btn variant="tonal" size="small" color="primary" @click="emit('update:modelValue', false)">关闭</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup>
import DoctorPanel from "./DoctorPanel.vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { dialogContentClass } = useCsxHostTheme();

const props = defineProps({
  modelValue: Boolean,
  api: {type: [Object, Function], required: true},
  pluginId: { type: String, default: "CloudSubscribeX" },
});
const emit = defineEmits(["update:modelValue"]);
</script>

<style scoped>
.doctor-dialog {
  max-height: 70vh;
}

.doctor-actions { border-top: 1px solid rgba(var(--v-border-color), var(--v-border-opacity)); }
</style>
