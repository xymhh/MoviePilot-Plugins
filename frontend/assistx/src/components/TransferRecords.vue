<script setup>
import { onMounted, onUnmounted, ref } from "vue";
import { apiGet, apiPost } from "../utils/api";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "ZhuShouX" },
});

const items = ref([]);
const loading = ref(false);
const message = ref("");
const messageColor = ref("info");

const headers = [
  { title: "源文件路径", key: "source_path", sortable: true },
  { title: "下载任务 ID", key: "task_id", sortable: true },
  { title: "当前状态", key: "state", sortable: true },
  { title: "消息 / 错误", key: "details", sortable: false },
  { title: "目标路径", key: "target_path", sortable: true },
  { title: "更新时间", key: "updated_at", sortable: true },
  { title: "MP 任务 ID", key: "mp_task_id", sortable: true },
  { title: "操作", key: "actions", sortable: false },
];

const states = {
  pending: { label: "等待整理", color: "info" },
  no_source_file: { label: "等待源文件", color: "warning" },
  skipped: { label: "按规则跳过", color: "info" },
  downloaded: { label: "下载完成", color: "info" },
  waiting_source: { label: "等待源文件", color: "warning" },
  submitting: { label: "正在提交 MP", color: "info" },
  submitted: { label: "已提交 MP，等待结果", color: "info" },
  organized: { label: "整理完成", color: "success" },
  succeeded: { label: "整理完成", color: "success" },
  accepted: { label: "MP 已接收", color: "info" },
  running: { label: "整理中", color: "info" },
  failed: { label: "整理失败", color: "error" },
  retry_wait: { label: "等待重试", color: "warning" },
  unknown: { label: "状态未知", color: "warning" },
  manual_review: { label: "需人工确认", color: "warning" },
};

function display(value) {
  return value === null || value === undefined || value === "" ? "-" : String(value);
}

function decorate(list) {
  if (!Array.isArray(list)) throw new Error("整理记录格式错误：data.items 应为数组");
  return list.filter((item) => item && typeof item === "object").map((item, index) => {
    // 仅使用后端逐文件 state；旧版 moved/status 及缺失状态不能证明整理成功。
    const state = typeof item.state === "string" && item.state ? item.state : "unknown";
    const status = Object.prototype.hasOwnProperty.call(states, state) ? states[state] : states.unknown;
    return {
      ...item,
      rowKey: JSON.stringify([item.record_id ?? item.task_id ?? "record", item.source_path ?? "", index]),
      state,
      stateLabel: status.label,
      stateColor: status.color,
    };
  });
}

async function load() {
  if (loading.value) return;
  loading.value = true;
  try {
    const res = await apiGet(props.api, props.pluginId, "transfer/ready");
    if (!res.success) throw new Error(res.message || "读取整理记录失败");
    items.value = decorate(res.data?.items ?? []);
    message.value = "";
  } catch (error) {
    message.value = String(error);
    messageColor.value = "warning";
  } finally {
    loading.value = false;
  }
}

const retrying = ref("");
async function retry(item) {
  if (retrying.value) return;
  retrying.value = item.record_id;
  try {
    const res = await apiPost(props.api, props.pluginId, "transfer/retry", { record_id: item.record_id });
    if (!res.success) throw new Error(res.message || "重试失败");
    await load();
  } catch (error) {
    message.value = String(error);
    messageColor.value = "warning";
  } finally { retrying.value = ""; }
}
let timer;
onMounted(() => { load(); timer = setInterval(load, 10000); });
onUnmounted(() => clearInterval(timer));
</script>

<template>
  <div class="assistx-records">
    <v-alert v-if="message" :type="messageColor" variant="tonal" density="compact" class="mb-3">
      {{ message }}
    </v-alert>
    <div class="d-flex align-center mb-3">
      <div>
        <div class="text-subtitle-2 font-weight-bold">逐文件整理记录（{{ items.length }}）</div>
        <div class="text-caption text-medium-emphasis">
          下载完成后直接提交 MP，沿用匹配目录的整理规则和命名模板。确认入库结果后显示完成；提交后可刷新查看进度。
        </div>
      </div>
      <v-spacer />
      <v-btn icon="mdi-refresh" size="small" variant="text" :loading="loading" title="刷新" @click="load" />
    </div>
    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-2" />
    <v-data-table
      v-else
      :headers="headers"
      :items="items"
      item-value="rowKey"
      density="compact"
      no-data-text="暂无逐文件整理记录（下载完成后将记录提交 MP 的状态）"
    >
      <template #[`item.source_path`]="{ item }">
        <div class="record-detail">{{ display(item.source_path) }}</div>
      </template>
      <template #[`item.task_id`]="{ item }">
        {{ display(item.task_id) }}
      </template>
      <template #[`item.state`]="{ item }">
        <v-chip size="x-small" variant="tonal" :color="item.stateColor">
          {{ item.stateLabel }}
        </v-chip>
        <div class="text-caption text-medium-emphasis">{{ item.state }}</div>
      </template>
      <template #[`item.details`]="{ item }">
        <div v-if="item.message" class="record-detail">{{ display(item.message) }}</div>
        <div v-if="item.error" class="record-detail text-error">{{ display(item.error) }}</div>
        <span v-if="!item.message && !item.error">-</span>
      </template>
      <template #[`item.target_path`]="{ item }">
        <div class="record-detail">{{ display(item.target_path) }}</div>
      </template>
      <template #[`item.updated_at`]="{ item }">
        {{ item.updated_at ? new Date(Number(item.updated_at) * 1000).toLocaleString() : "-" }}
      </template>
      <template #[`item.mp_task_id`]="{ item }">
        {{ display(item.mp_task_id) }}
      </template>
      <template #[`item.actions`]="{ item }">
        <v-btn v-if="item.record_id && ['failed', 'no_source_file'].includes(item.state)"
          size="small" variant="text" :loading="retrying === item.record_id" @click="retry(item)">重试整理</v-btn>
        <span v-else>-</span>
      </template>
    </v-data-table>
  </div>
</template>

<style scoped>
.record-detail {
  min-width: 180px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
