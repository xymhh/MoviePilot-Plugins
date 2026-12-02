<template>
  <div class="tab-pane search-tab">
    <v-card variant="outlined">
      <v-card-item>
        <v-card-title class="text-subtitle-1">搜索入口</v-card-title>
        <v-card-subtitle>立即搜索全部订阅，或手动添加一条资源；下方是搜索配置</v-card-subtitle>
        <template #append>
          <v-btn
            variant="tonal"
            color="secondary"
            size="small"
            prepend-icon="mdi-link-variant-plus"
            @click="emit('manual-add')">
            手动添加
          </v-btn>
          <v-btn
            variant="flat"
            color="primary"
            size="small"
            prepend-icon="mdi-magnify"
            class="ml-2"
            @click="emit('immediate-search')">
            立即搜索
          </v-btn>
        </template>
      </v-card-item>
    </v-card>

    <section aria-label="搜索失败记录" class="mt-4">
      <button type="button" class="failure-toggle" @click="failuresOpen = !failuresOpen">
        <span class="text-subtitle-1">搜索失败记录</span>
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

    <section aria-label="搜索配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">搜索配置</div>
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
import {onMounted, ref} from "vue";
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
const failuresOpen = ref(true)
onMounted(() => {
  if (window.innerWidth <= 768) failuresOpen.value = false
})
const emit = defineEmits([
  "save",
  "manual-add",
  "immediate-search",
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
