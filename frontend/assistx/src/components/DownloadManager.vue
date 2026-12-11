<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";
import { apiGet, apiPostPath } from "../utils/api";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "ZhuShouX" },
});

const loading = ref(false);
const message = ref("");
const messageColor = ref("info");
const refreshing = ref(false);
const autoRefresh = ref(true);
const busyId = ref("");
let timer = null;

const headers = [
  { title: "任务名称", key: "name", sortable: true },
  { title: "状态", key: "status", sortable: true },
  { title: "进度", key: "percent", sortable: true, width: "180px" },
  { title: "大小", key: "sizeText", sortable: true },
  { title: "速度", key: "speedText", sortable: true },
  { title: "操作", key: "actions", sortable: false, width: "140px" },
];

function formatSize(bytes) {
  const value = Number(bytes) || 0;
  if (value <= 0) return "-";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let index = 0;
  let size = value;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  return `${size.toFixed(1)} ${units[index]}`;
}

const rows = ref([]);
function decorate(list) {
  return (list || []).map((task) => ({
    ...task,
    sizeText: formatSize(task.size),
    speedText: task.speed > 0 ? `${formatSize(task.speed)}/s` : "-",
  }));
}

function notify(text, color = "info") {
  message.value = text;
  messageColor.value = color;
}

async function loadTasks(silent = false) {
  if (!silent) loading.value = true;
  else refreshing.value = true;
  try {
    const res = await apiGet(props.api, props.pluginId, "downloads/active");
    if (!res.success) throw new Error(res.message || "读取任务失败");
    rows.value = decorate(res.data?.tasks || []);
    if (!silent) message.value = "";
  } catch (error) {
    notify(String(error), "warning");
  } finally {
    loading.value = false;
    refreshing.value = false;
  }
}

function scheduleRefresh() {
  if (timer) clearInterval(timer);
  timer = null;
  if (autoRefresh.value) {
    timer = setInterval(() => loadTasks(true), 10000);
  }
}

async function act(task, action) {
  busyId.value = `${task.id}:${action}`;
  try {
    const res = await apiPostPath(
      props.api, props.pluginId, "downloads", task.id, action,
    );
    if (!res.success) throw new Error(res.message || `操作失败：${action}`);
    notify(`${action === "pause" ? "暂停" : action === "resume" ? "继续" : "删除"}任务成功`, "success");
    await loadTasks(true);
  } catch (error) {
    notify(String(error), "error");
  } finally {
    busyId.value = "";
  }
}

onMounted(() => {
  loadTasks();
  scheduleRefresh();
});
onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
});
</script>

<template>
  <div class="assistx-downloads">
    <v-alert v-if="message" :type="messageColor" variant="tonal" density="compact" class="mb-3">
      {{ message }}
    </v-alert>
    <div class="d-flex align-center mb-3">
      <div class="text-subtitle-2 font-weight-bold">Gopeed 任务（{{ rows.length }}）</div>
      <v-spacer />
      <v-switch
        v-model="autoRefresh"
        label="10 秒自动刷新"
        density="compact"
        hide-details
        class="mr-3"
        @update:model-value="scheduleRefresh"
      />
      <v-btn
        icon="mdi-refresh"
        size="small"
        variant="text"
        :loading="refreshing"
        title="手动刷新"
        @click="loadTasks"
      />
    </div>
    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-2" />
    <v-data-table
      v-else
      :headers="headers"
      :items="rows"
      item-value="id"
      density="compact"
      :no-data-text="'暂无下载任务（在 MP 搜索页下载后，任务会出现在这里）'"
      class="assistx-table"
    >
      <template #[`item.status`]="{ item }">
        <v-chip size="x-small" variant="tonal" :color="item.status === '完成' ? 'success' : item.status === '失败' ? 'error' : item.status === '已暂停' ? 'warning' : 'primary'">
          {{ item.status }}
        </v-chip>
      </template>
      <template #[`item.percent`]="{ item }">
        <v-progress-linear :model-value="item.percent" height="8" rounded :color="item.percent >= 100 ? 'success' : 'primary'" />
        <div class="text-caption">{{ item.percent }}%</div>
      </template>
      <template #[`item.actions`]="{ item }">
        <v-btn
          v-if="item.status !== '完成'"
          icon="mdi-pause"
          size="x-small"
          variant="text"
          title="暂停"
          :loading="busyId === `${item.id}:pause`"
          @click="act(item, 'pause')"
        />
        <v-btn
          v-if="item.status === '已暂停'"
          icon="mdi-play"
          size="x-small"
          variant="text"
          title="继续"
          :loading="busyId === `${item.id}:resume`"
          @click="act(item, 'resume')"
        />
        <v-btn
          icon="mdi-delete"
          size="x-small"
          variant="text"
          color="error"
          title="删除"
          :loading="busyId === `${item.id}:delete`"
          @click="act(item, 'delete')"
        />
      </template>
    </v-data-table>
  </div>
</template>
