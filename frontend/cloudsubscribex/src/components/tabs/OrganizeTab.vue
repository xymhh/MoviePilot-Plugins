<template>
  <div class="tab-pane organize-tab">
    <!-- #46 §6：整理页第一版只有配置 + 失败记录。整理扫描/定时状态没有
      聚合接口（现有接口只有配置字段与失败记录），不造假数据；待后端
      补整理状态聚合接口后这里再挂状态卡片。 -->
    <v-alert type="info" variant="tonal" density="compact">
      整理状态（扫描进度、定时任务）暂无聚合接口，本页先放整理配置与整理失败记录。
    </v-alert>

    <section aria-label="整理失败记录" class="mt-4">
      <div class="text-subtitle-1 mb-2">整理失败记录</div>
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

    <section aria-label="整理配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">整理配置</div>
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
import TabConfigSection from "./TabConfigSection.vue";
import TabFailureTable from "./TabFailureTable.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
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
