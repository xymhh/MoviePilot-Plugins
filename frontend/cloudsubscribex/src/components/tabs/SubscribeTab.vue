<template>
  <div class="tab-pane subscribe-tab">
    <!-- #46 §6：订阅页收窄——转存统计（StatsGrid）与最近转存已移出，
      仪表盘 Dashboard.vue 已有同一份 /overview 数据，不再两处并存。
      这里只留运行中的订阅任务 + 本模块失败记录 + 榜单自动订阅配置。 -->
    <RuntimeCard :runtime="runtime" :active="active" @stop-task="emit('stop-task', $event)" />

    <section aria-label="订阅失败记录" class="mt-4">
      <div class="text-subtitle-1 mb-2">订阅失败记录</div>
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

    <section aria-label="订阅配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">订阅配置</div>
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
import RuntimeCard from "../dashboard/RuntimeCard.vue";
import TabConfigSection from "./TabConfigSection.vue";
import TabFailureTable from "./TabFailureTable.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  runtime: { type: Object, required: true },
  active: { type: Boolean, default: false },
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
  "stop-task",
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
