<template>
  <!-- #46 §6：失败记录分模块的表头属性（各页签共用）。
    后端 /page_data 目前只按页取失败记录、不支持按模块筛选，
    这里传的是本页已加载失败记录里的本模块切片（total 即切片长度，
    单页），翻页与服务端筛选需后端补 stage 参数，见报告。 -->
  <HistoryTable
    :api="api"
    :items="failures"
    :page="1"
    :page-size="10"
    :total="failures.length"
    :total-pages="1"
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
</template>

<script setup>
import HistoryTable from "../dashboard/HistoryTable.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  failures: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  retryingKey: { type: String, default: "" },
  deletingKey: { type: String, default: "" },
  statusFilter: { type: String, default: "" },
})
const emit = defineEmits([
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
