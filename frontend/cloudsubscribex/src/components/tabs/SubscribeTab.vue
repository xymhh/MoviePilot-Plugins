<template>
  <div class="tab-pane subscribe-tab">
    <!-- #46 §6：订阅页收窄——转存统计（StatsGrid）与最近转存已移出，
      仪表盘 Dashboard.vue 已有同一份 /overview 数据，不再两处并存。
      这里只留运行中的订阅任务 + 本模块失败记录 + 榜单自动订阅配置。 -->
    <RuntimeCard :runtime="runtime" :active="active" @stop-task="emit('stop-task', $event)" />

    <section aria-label="订阅失败记录" class="mt-4">
      <button type="button" class="failure-toggle" @click="failuresOpen = !failuresOpen">
        <span class="text-subtitle-1">订阅失败记录</span>
        <v-chip v-if="failures.length" size="x-small" variant="tonal" color="error">{{ failures.length }}</v-chip>
        <v-spacer />
        <v-icon :icon="failuresOpen ? 'mdi-chevron-up' : 'mdi-chevron-down'" size="20" />
      </button>
      <TabFailureTable v-show="failuresOpen"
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
import {onMounted, ref} from "vue";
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
// #46 移动端：失败记录默认折叠成一行，桌面端保持展开。
const failuresOpen = ref(true)
onMounted(() => {
  if (window.innerWidth <= 768) failuresOpen.value = false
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

<style scoped>
.failure-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 44px;
  padding: 0 4px;
  background: transparent;
  border: 0;
  text-align: left;
  cursor: pointer;
}
</style>
