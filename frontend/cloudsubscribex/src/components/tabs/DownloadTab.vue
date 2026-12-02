<template>
  <div class="tab-pane download-tab">
    <!-- #46 §6：离线任务由「更多」菜单弹窗改为本页常驻（OfflineTasksPanel）。 -->
    <OfflineTasksPanel
      v-if="offlineSupported"
      :api="api"
      :plugin-id="pluginId"
      :active="active"
      :show-close="false" />
    <v-alert v-else type="info" variant="tonal" density="compact">
      当前网盘驱动不支持离线任务。
    </v-alert>

    <!-- 3.7.6：只读状态卡已删；阈值仍是驱动页的配置字段，不受
      影响。本页只留离线任务 + 下载管理配置。 -->

    <!-- 3.7.5：下载失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。 -->
    <section aria-label="下载管理配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">下载管理配置</div>
      <TabConfigSection
        :api="api"
        :section="section"
        :config="config"
        :options="options"
        :dirty="dirty"
        :saving="saving"
        @save="emit('save')" />
    </section>
  </div>
</template>

<script setup>
import OfflineTasksPanel from "../dialogs/OfflineTasksPanel.vue";
import TabConfigSection from "./TabConfigSection.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  active: { type: Boolean, default: false },
  offlineSupported: { type: Boolean, default: false },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits([
  "save",
])
</script>
