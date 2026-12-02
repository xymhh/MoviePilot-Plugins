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

    <!-- 上传背压快照：只读，来自 /runtime 的 backpressure 字段
      （core/services/runtime.py:68-94）。阈值配置字段由驱动实施方在
      definition.py 加 FieldSpec，本页不重复加，只读展示。 -->
    <v-card variant="outlined" class="mt-4">
      <v-card-item>
        <v-card-title class="text-subtitle-1">上传背压</v-card-title>
        <v-card-subtitle>只在 organize_after_upload 开启时生效；阈值由驱动页配置</v-card-subtitle>
      </v-card-item>
      <v-card-text class="text-body-2">
        <span v-if="backpressure.paused" class="text-warning font-weight-medium">已暂停下载</span>
        <span v-else class="text-success font-weight-medium">下载进行中</span>
        <span class="text-medium-emphasis">
          · 待上传（非秒传）{{ backpressure.pending_nonrapid || 0 }} 个 · 阈值 {{ backpressure.threshold ?? 2 }}
        </span>
      </v-card-text>
    </v-card>

    <section aria-label="下载失败记录" class="mt-4">
      <div class="text-subtitle-1 mb-2">下载失败记录</div>
      <TabFailureTable
        :api="api"
        :failures="failures"
        :loading="loading"
        :retrying-key="retryingKey"
        :deleting-key="deletingKey"
        :status-filter="statusFilter"
        @refresh="emit('refresh')"
        @query-change="emit('query-change', $event)"
        @clear="emit('clear')"
        @retry="emit('retry', $event)"
        @retry-failed="emit('retry-failed', $event)"
        @retry-selected="emit('retry-selected', $event)"
        @mark-success="emit('mark-success', $event)"
        @delete="emit('delete', $event)"
        @delete-records="emit('delete-records', $event)"
        @selection-change="emit('selection-change', $event)"
        @open-media="emit('open-media', $event)" />
    </section>

    <section aria-label="下载配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">下载配置</div>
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
import TabFailureTable from "./TabFailureTable.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  active: { type: Boolean, default: false },
  offlineSupported: { type: Boolean, default: false },
  backpressure: { type: Object, default: () => ({}) },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
  failures: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  retryingKey: { type: String, default: "" },
  deletingKey: { type: String, default: "" },
  statusFilter: { type: String, default: "" },
})
const emit = defineEmits([
  "save",
  "refresh",
  "query-change",
  "clear",
  "retry",
  "retry-failed",
  "retry-selected",
  "mark-success",
  "delete",
  "delete-records",
  "selection-change",
  "open-media",
])
</script>
