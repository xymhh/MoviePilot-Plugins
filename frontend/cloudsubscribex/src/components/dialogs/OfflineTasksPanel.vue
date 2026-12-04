<!-- 3.9.8：离线任务面板——复刻原型卡片/行形态（.card/.card-in/
  .card-head/.irow/.badge/.btn/.progress），不再用 Vuetify 组件。
  数据与接口不变：GET /offline、POST /offline/refresh（强制刷新）、
  POST /offline/retry、POST /offline/delete(_batch)；进行中任务
  30 秒、空闲 120 秒自动轮询。OfflineTasksDialog.vue 是它的弹窗壳，
  DownloadTab.vue 直接嵌本面板做下载页常驻列表（同一份逻辑）。 -->
<template>
  <div class="card offline-panel">
    <div class="card-in">
      <div class="card-head offline-header">
        <span class="ci"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5" /><path d="M4 19.5h16" /></svg></span>
        <h2>网盘离线任务</h2>
        <span class="badge blue">{{ tasks.length }}</span>
        <span class="spacer" />
        <div class="offline-header-actions">
          <button v-if="tasks.length" type="button" class="btn ghost sm" title="全选或取消全选" @click="toggleSelectAll">
            {{ allSelected ? "取消全选" : "全选" }}
          </button>
          <button
            v-if="selectedRetryKeys.length"
            type="button"
            class="btn tonal sm"
            title="重试所选任务"
            :disabled="retrying"
            @click="retryTasks(selectedRetryKeys)">
            重试（{{ selectedRetryKeys.length }}）
          </button>
          <button
            v-if="selectedKeys.length"
            type="button"
            class="btn danger sm"
            title="删除所选任务"
            @click="askDeleteSelected">
            删除（{{ selectedKeys.length }}）
          </button>
          <button type="button" class="btn ghost sm" title="刷新任务" :disabled="loading" @click="refreshAll">
            {{ loading ? "刷新中…" : "刷新" }}
          </button>
          <button v-if="showClose" type="button" class="btn ghost sm" title="关闭" @click="emit('close')">关闭</button>
        </div>
      </div>

      <div class="card-body offline-body">
        <div v-if="quota.total" class="quota-bar">
          <div class="quota-line">
            <span class="quota-title">离线额度</span>
            <span>剩余 {{ quota.remaining }} / {{ quota.total }}</span>
            <span class="quota-dim">已用 {{ quota.used }}</span>
            <span v-if="quota.max_size_gb" class="quota-dim">单任务最大 {{ quota.max_size_gb }} GB</span>
          </div>
          <div class="bar"><i :style="{ width: `${quotaPercent}%` }" /></div>
        </div>
        <div v-if="error" class="banner error flat">
          <span>{{ error }}</span>
          <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="error = ''">✕</button>
        </div>

        <div v-if="success" class="banner success flat">
          <span>{{ success }}</span>
          <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="success = ''">✕</button>
        </div>

        <div v-if="loading && !tasks.length" class="offline-loading">
          <div class="progress"><i class="indeterminate" /></div>
          <span>正在加载离线任务…</span>
        </div>

        <div v-else-if="!tasks.length" class="empty-state">
          <div class="empty-state-title">暂无离线任务</div>
        </div>

        <div v-else class="task-list">
          <div
            v-for="(task, index) in tasks"
            :key="task.id || `${task.name}-${index}`"
            class="task-item">
            <div class="task-row">
              <div class="task-leading">
                <input
                  v-if="taskSelectionKey(task)"
                  type="checkbox"
                  :checked="selectedKeys.includes(taskSelectionKey(task))"
                  aria-label="选择离线任务"
                  @change="toggleTaskSelection(task)" />
                <span :class="['task-dot', `is-${statusColor(task.state, task.failed, task.finalized)}`]" />
              </div>
              <div class="task-copy">
                <div class="task-heading">
                  <div class="task-name">
                    {{ task.target_name || task.name || "未命名任务" }}
                  </div>
                  <span :class="['badge', STATUS_BADGE[statusColor(task.state, task.failed, task.finalized)] || 'blue']">
                    {{ taskStatusText(task) }}
                  </span>
                  <span class="task-percent">
                    {{ formatPercent(progressValue(task)) }}
                  </span>
                </div>
                <div class="progress task-progress"><i :style="{ width: `${progressValue(task)}%` }" /></div>
                <div class="task-details">
                  <span>{{ formatSize(task.size) }}</span>
                  <span v-if="task.cloud_dir" class="task-directory">
                    {{ task.cloud_dir }}
                  </span>
                  <span class="task-time">{{ formatTime(task.add_time) }}</span>
                </div>
              </div>
              <div class="task-actions">
                <button
                  v-if="canRetry(task)"
                  type="button"
                  class="btn tonal sm"
                  title="立即重试"
                  :disabled="retryingKey === taskRetryKey(task)"
                  @click="retryTasks([taskRetryKey(task)])">
                  立即重试
                </button>
                <button
                  v-if="taskSelectionKey(task)"
                  type="button"
                  class="btn danger sm"
                  title="删除任务"
                  @click="askDelete(task)">
                  删除任务
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <Teleport to="body">
    <div
      v-if="confirmVisible"
      class="overlay csx-scope"
      :data-csx-theme="themeMode">
      <div class="sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <h3>删除离线任务</h3>
          <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="confirmVisible = false">✕</button>
        </div>
        <div class="sheet-body">
          <div>{{ deleteConfirmText }}</div>
          <label class="delete-source-check">
            <input v-model="deleteSourceFile" type="checkbox" />
            <span>同时删除网盘原文件</span>
          </label>
        </div>
        <div class="sheet-foot">
          <span class="spacer" />
          <button type="button" class="btn ghost sm" @click="confirmVisible = false">取消</button>
          <button type="button" class="btn danger sm" :disabled="deleting" @click="deleteTask">
            {{ deleting ? "删除中…" : "确认删除" }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import {computed, onBeforeUnmount, onMounted, ref, watch} from "vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { themeMode } = useCsxHostTheme();

// 3.9.8：Vuetify 颜色名 → 原型 .badge 类（error/success/warning/info
// 只在 taskStatusText 内部用颜色名，徽标类走这张表）。
const STATUS_BADGE = { error: "red", success: "green", warning: "amber", info: "blue" };

const props = defineProps({
  api: {type: [Object, Function], required: true},
  pluginId: { type: String, default: "CloudSubscribeX" },
  // 为 true 时才拉取与自动刷新（下载页激活时传 active）。
  active: { type: Boolean, default: true },
  // 弹窗壳里显示关闭按钮；页签常驻时隐藏。
  showClose: { type: Boolean, default: true },
})
const emit = defineEmits(["close"]);
const tasks = ref([]);
const quota = ref({});
const updatedAt = ref(0);
const loading = ref(false);
const deleting = ref(false);
const error = ref("");
const success = ref("");
const confirmVisible = ref(false);
const pendingTask = ref(null);
const selectedKeys = ref([]);
const retrying = ref(false);
const retryingKey = ref("");
const batchDeleting = ref(false);
const deleteSourceFile = ref(false);
let refreshTimer = null;
let loadRequest = null;

const updatedText = computed(() => (updatedAt.value ? new Date(updatedAt.value * 1000).toLocaleString() : "尚未检查"));
const selectableKeys = computed(() => tasks.value.map(taskSelectionKey).filter(Boolean));
const allSelected = computed(
  () => selectableKeys.value.length > 0 && selectableKeys.value.every((key) => selectedKeys.value.includes(key)),
)
const selectedTasks = computed(() => {
  const keys = new Set(selectedKeys.value);
  return tasks.value.filter((task) => keys.has(taskSelectionKey(task)));
})
const selectedHashes = computed(() => selectedTasks.value.map((task) => String(task.id || "").trim()).filter(Boolean));
const selectedPendingKeys = computed(() =>
  selectedTasks.value.map((task) => String(task.pending_key || "").trim()).filter(Boolean),
)
const selectedRetryKeys = computed(() =>
  selectedKeys.value.filter((key) => {
    const task = tasks.value.find((item) => taskSelectionKey(item) === key);
    return task && canRetry(task);
  }),
)
const quotaPercent = computed(() =>
  quota.value.total ? Math.min(100, Math.max(0, (Number(quota.value.used || 0) / Number(quota.value.total)) * 100)) : 0,
)
const deleteConfirmText = computed(() =>
  batchDeleting.value
    ? `确认删除所选 ${selectedKeys.value.length} 个任务？已下载文件默认会保留。`
    : `确认删除${
        pendingTask.value?.finalize_pending ? "后处理任务" : "离线任务"
    }“${pendingTask.value?.name || "未命名任务"}”？已下载文件默认会保留。`,
)

function unwrapResponse(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) {
    return raw.data;
  }
  return raw || {};
}

function formatSize(bytes) {
  let value = Number(bytes || 0);
  for (const unit of ["B", "KB", "MB", "GB", "TB"]) {
    if (value < 1024 || unit === "TB") return `${value.toFixed(1)} ${unit}`;
    value /= 1024;
  }
}

function formatPercent(value) {
  return `${Number(value || 0).toFixed(1)}%`;
}

function formatTime(timestamp) {
  return Number(timestamp) > 0 ? new Date(Number(timestamp) * 1000).toLocaleString() : "未知";
}

function statusColor(state, failed = false, finalized = false) {
  if (failed) return "error";
  if (finalized) return "success";
  return state === "completed" ? "success" : state === "retrying" ? "warning" : "info";
}

function taskIcon(task) {
  if (task?.failed) return "mdi-alert-circle-outline";
  if (task?.finalized) return "mdi-check-circle-outline";
  if (task?.finalize_pending && task?.completed) return "mdi-file-sync-outline";
  if (task?.state === "completed") return "mdi-check-circle-outline";
  return "mdi-drive-download-outline";
}

function taskStatusText(task) {
  if (task?.finalize_pending && task?.completed) return "待整理";
  if (task?.finalized) return task.finalized_text || "已入库";
  return task?.status_text || "未知状态";
}

function progressValue(task) {
  if (task?.finalized) return 100;
  if (task?.completed && !task?.failed) return 100;
  return Math.max(0, Math.min(100, Number(task?.percent || 0)));
}

function isStreamingState(task) {
  if (task?.finalized || task?.completed) return false;
  return ["queued", "running", "retrying", "processing"].includes(task?.state);
}

async function load(force = false) {
  if (loadRequest) return loadRequest;
  stopAutoRefresh();
  loadRequest = (async () => {
    loading.value = true;
    error.value = "";
    try {
      const response = unwrapResponse(
        force
          ? await props.api.post(`plugin/${props.pluginId}/offline/refresh`)
          : await props.api.get(`plugin/${props.pluginId}/offline`),
      )
      if (response.success === false) {
        throw new Error(response.message || "加载失败");
      }
      const snapshot = response.data?.data || response.data || response;
      tasks.value = Array.isArray(snapshot) ? snapshot : Array.isArray(snapshot?.tasks) ? snapshot.tasks : [];
      updatedAt.value = Number(snapshot?.updated_at || 0);
      quota.value = snapshot?.quota && typeof snapshot.quota === "object" ? snapshot.quota : {};
      const availableKeys = new Set(tasks.value.map(taskSelectionKey).filter(Boolean));
      selectedKeys.value = selectedKeys.value.filter((key) => availableKeys.has(key));
    } catch (loadError) {
      error.value = loadError.message || "加载失败";
    } finally {
      loading.value = false;
      loadRequest = null;
      scheduleAutoRefresh();
    }
  })()
  return loadRequest;
}

async function refreshAll() {
  success.value = "";
  await load(true);
}

function hasPendingTasks() {
  return tasks.value.some((task) => task?.finalize_pending || (!task?.completed && !task?.failed));
}

function scheduleAutoRefresh() {
  stopAutoRefresh();
  if (!props.active || document.visibilityState === "hidden") return;
  const delay = hasPendingTasks() ? 30000 : 120000;
  refreshTimer = window.setTimeout(() => {
    refreshTimer = null;
    void load(false);
  }, delay)
}

function stopAutoRefresh() {
  if (refreshTimer === null) return;
  window.clearTimeout(refreshTimer);
  refreshTimer = null;
}

function handleVisibilityChange() {
  if (document.visibilityState === "hidden") {
    stopAutoRefresh();
  } else if (props.active) {
    void load(false);
  }
}

async function retryTasks(pendingKeys) {
  const keys = [...new Set((pendingKeys || []).filter(Boolean))];
  if (!keys.length) return;
  retrying.value = keys.length > 1;
  retryingKey.value = keys.length === 1 ? keys[0] : "";
  error.value = "";
  try {
    const response = unwrapResponse(
      await props.api.post(`plugin/${props.pluginId}/offline/retry`, {
        pending_keys: keys.filter((key) => key.startsWith("pending:")).map((key) => key.slice(8)),
        task_ids: keys.filter((key) => key.startsWith("offline:")).map((key) => key.slice(8)),
      }),
    )
    if (response.success === false) {
      throw new Error(response.message || "重试失败");
    }
    await load(true);
  } catch (retryError) {
    error.value = retryError.message || "重试失败";
  } finally {
    retrying.value = false;
    retryingKey.value = "";
  }
}

function canRetry(task) {
  return Boolean(task?.failed || (task?.finalize_pending && task?.completed));
}

function taskRetryKey(task) {
  if (task?.failed && task?.id) return `offline:${task.id}`;
  if (task?.finalize_pending && task?.pending_key) return `pending:${task.pending_key}`;
  return "";
}

function taskSelectionKey(task) {
  if (task?.id) return `offline:${task.id}`;
  if (task?.pending_key) return `pending:${task.pending_key}`;
  return "";
}

function toggleTaskSelection(task) {
  const key = taskSelectionKey(task)
  if (!key) return
  selectedKeys.value = selectedKeys.value.includes(key)
    ? selectedKeys.value.filter((k) => k !== key)
    : [...selectedKeys.value, key]
}

function toggleSelectAll() {
  selectedKeys.value = allSelected.value ? [] : [...selectableKeys.value];
}

function askDelete(task) {
  batchDeleting.value = false;
  pendingTask.value = task;
  deleteSourceFile.value = false;
  confirmVisible.value = true;
}

function askDeleteSelected() {
  if (!selectedKeys.value.length) return;
  batchDeleting.value = true;
  pendingTask.value = null;
  deleteSourceFile.value = false;
  confirmVisible.value = true;
}

async function deleteTask() {
  if (!pendingTask.value && !batchDeleting.value) return;
  deleting.value = true;
  success.value = "";
  try {
    const response = unwrapResponse(
      batchDeleting.value
        ? await props.api.post(`plugin/${props.pluginId}/offline/delete_batch`, {
          task_ids: selectedHashes.value,
          pending_keys: selectedPendingKeys.value,
          delete_source_file: deleteSourceFile.value,
        })
        : await props.api.post(`plugin/${props.pluginId}/offline/delete`, {
          task_id: pendingTask.value.id,
          pending_key: pendingTask.value.pending_key,
          delete_source_file: deleteSourceFile.value,
        }),
    )
    if (response.success === false) {
      throw new Error(response.message || "删除失败");
    }
    confirmVisible.value = false;
    pendingTask.value = null;
    selectedKeys.value = [];
    batchDeleting.value = false;
    await load(false);
    success.value = response.message || "任务已删除";
  } catch (deleteError) {
    error.value = deleteError.message || "删除失败";
  } finally {
    deleting.value = false;
  }
}

watch(
  () => props.active,
  (value) => {
    if (value) {
      void load(false);
    } else {
      stopAutoRefresh();
    }
  },
  {immediate: true},
)

onMounted(() => document.addEventListener("visibilitychange", handleVisibilityChange));
onBeforeUnmount(() => {
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  stopAutoRefresh();
})
</script>

<style scoped>
.offline-panel {
  margin-bottom: 14px;
}

.offline-header {
  flex-wrap: wrap;
}
.offline-header .spacer {
  flex: 1;
}
.offline-header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.offline-body {
  min-height: 220px;
}

.quota-bar {
  background: var(--inset);
  border: 1px solid var(--hair2);
  border-radius: 12px;
  padding: 10px 12px;
  margin-bottom: 12px;
}
.quota-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 10px;
  font-size: 0.76rem;
  color: var(--text2);
}
.quota-title {
  font-weight: 620;
  color: var(--text);
}
.quota-dim {
  color: var(--text3);
}
.quota-bar .bar {
  margin-top: 8px;
}

.offline-loading {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 24px 8px;
  font-size: 0.82rem;
  color: var(--text2);
}
.offline-loading .progress > i.indeterminate {
  width: 40% !important;
  animation: csx-offline-indeterminate 1.4s ease-in-out infinite alternate;
}
@keyframes csx-offline-indeterminate {
  from { margin-left: 0; }
  to { margin-left: 60%; }
}

.empty-state {
  padding: 64px 16px;
  text-align: center;
}
.empty-state-title {
  font-size: 0.85rem;
  color: var(--text2);
}

.task-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.task-item {
  border: 1px solid var(--hair2);
  border-radius: 12px;
  padding: 8px 10px;
  background: var(--card);
}

.task-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-width: 0;
}

.task-leading {
  display: flex;
  align-items: center;
  gap: 6px;
}
.task-leading input[type="checkbox"] {
  width: 18px;
  height: 18px;
  accent-color: #2eb8f0;
}
.task-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex: none;
  background: var(--seg-bg);
}
.task-dot.is-error { background: var(--red); }
.task-dot.is-success { background: var(--green); }
.task-dot.is-warning { background: var(--amber); }
.task-dot.is-info { background: var(--blue-strong); }

.task-copy {
  min-width: 0;
}

.task-heading {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.task-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.85rem;
  font-weight: 560;
}

.task-percent {
  min-width: 48px;
  text-align: right;
  font-size: 0.76rem;
  color: var(--text2);
  font-variant-numeric: tabular-nums;
}

.task-progress {
  margin: 6px 0;
}

.task-details {
  display: flex;
  align-items: flex-end;
  flex-wrap: nowrap;
  gap: 6px 14px;
  line-height: 1.25;
  font-size: 0.76rem;
  color: var(--text2);
}

.task-directory {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-time {
  flex: 0 0 auto;
  margin-left: auto;
  white-space: nowrap;
}

.task-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  flex-wrap: nowrap;
  white-space: nowrap;
}

.delete-source-check {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  font-size: 0.84rem;
  cursor: pointer;
}
.delete-source-check input {
  width: 18px;
  height: 18px;
  accent-color: #ff3b30;
}

.sheet-foot .spacer {
  flex: 1;
}

@media (max-width: 600px) {
  .offline-header-actions .btn {
    padding: 4px 8px;
  }
  .task-row {
    gap: 4px;
  }
  .task-item {
    padding: 6px 8px;
  }
  .task-actions {
    flex-direction: column;
    gap: 0;
  }
  .task-details {
    font-size: 0.7rem;
  }
}
</style>
