<!-- 3.9.8：MP 首页紧凑 widget（Dashboard expose，直挂 MP 首页，无
  CsxWindow）。结构按原型卡片：.card > .card-in > .card-head（cloud
  图标 + 标题 + 运行状态徽章）> .card-body（运行状态行 + 转存统计
  数值行）> 底部刷新行。不再用 v-card / v-avatar / v-chip / v-btn /
  v-alert / v-progress-circular，改原型 .btn/.badge/.card 类 + Tailwind
  布局类；图标用原型 P 对象描边 SVG。数据逻辑一字未动：/overview +
  runtime SSE + 定时刷新，props/emits 全保留。 -->
<template>
  <CheckinDashboard
    v-if="isCheckinDashboard"
    :api="api"
    :config="config"
    :allow-refresh="allowRefresh"
    :refresh-interval="refreshInterval" />
  <div v-else ref="widgetRef" class="cloud-dashboard csx-scope">
    <div class="card">
      <div class="card-in">
        <div class="card-head">
          <span class="ci" v-html="ico('cloud')" />
          <h2>{{ cardTitle }}</h2>
          <span :class="['badge', statusColor === 'success' ? 'green' : statusColor === 'warning' ? 'amber' : 'blue']">
            {{ statusText }}
          </span>
        </div>
        <div class="card-body">
          <div v-if="loading && !loaded" class="dashboard-state">
            <span class="dashboard-spinner" />
          </div>
          <div v-else-if="error" class="banner error flat">{{ error }}</div>
          <template v-else-if="loaded">
            <div class="runtime-line">
              <span :class="['runtime-mark', `runtime-mark--${statusColor}`]" />
              <div class="runtime-copy">
                <strong>{{ statusText }}</strong>
                <span>{{ overview.runtime?.task || "当前没有订阅处理任务" }}</span>
              </div>
              <span class="badge blue nodot">{{ activeTaskCount }} 个任务</span>
            </div>

            <!-- 3.9.15-dev.18：STRM 首条 error 告警（只读运行时快照
              overview.runtime.strm_health，经 SSE 更新；无 error 时
              不渲染、不占位）。 -->
            <div v-if="strmFirstError" class="strm-error-line" role="alert" :title="strmFirstError.message || ''">
              <span class="badge red nodot">STRM</span>
              <span class="strm-error-msg">{{ strmFirstError.message || "" }}</span>
            </div>

            <div class="metric-grid">
              <div v-for="item in overview.stats || []" :key="item.title">
                <span>{{ item.title }}</span>
                <strong>{{ item.value ?? 0 }}</strong>
              </div>
            </div>
          </template>
        </div>
        <div v-if="allowRefresh" class="dashboard-actions">
          <span class="dashboard-updated">{{ refreshedText || "等待更新" }}</span>
          <span class="spacer" />
          <button
            type="button"
            class="btn ghost icon"
            :disabled="loading"
            title="刷新"
            aria-label="刷新"
            @click="loadOverview"
            v-html="ico('refresh')" />
        </div>
      </div>
    </div>
    <!-- 3.9.15-dev.17：上传进度卡（只显示无法秒传的真上传；数据走
      /runtime + SSE 的 overview.runtime.uploads，无 uploads 时隐藏，
      前端不新增轮询）。 -->
    <UploadProgressCard :uploads="overview.runtime?.uploads || []" />
  </div>
</template>

<script setup>
import {computed, onMounted, onUnmounted, ref, watch} from "vue";
import {connectRuntimeStream} from "../utils/runtimeStream.js";
import CheckinDashboard from "./dashboard/CheckinDashboard.vue";
import UploadProgressCard from "./dashboard/UploadProgressCard.vue";
import { useCsxHostTheme } from "../composables/useCsxHostTheme.js";

// 原型 P 对象描边 SVG，路径一字未改；本 widget 只用 cloud / refresh。
const ICONS = {
  cloud: '<path d="M7 18a4.5 4.5 0 1 1 .6-8.96A5.5 5.5 0 0 1 18.3 11 3.8 3.8 0 0 1 17.5 18H7z"/>',
  refresh: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.8 3.8v4h-4"/>',
};
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}

// 3.8.2：首页 widget 直挂 MP 首页（Dashboard expose，无 CsxWindow），
// 根节点自己挂 .csx-scope 并同步宿主主题；widgetRef 此前只在模板里
// 引用、未在 script 里声明，这里一并声明。
const widgetRef = ref(null);

const props = defineProps({
  api: {type: Object, default: () => ({})},
  config: {type: Object, default: () => ({attrs: {}})},
  allowRefresh: {type: Boolean, default: true},
  refreshInterval: {type: Number, default: 0},
  // 3.8.5：宿主把官方 SDK v1 经 :host-sdk 传给联邦入口组件（见
  // PluginHostProps.hostSdk）；主题同步改走 SDK 的 environment 能力。
  hostSdk: {type: Object, default: null},
})

// 3.8.5：显式 hostSdk 优先于 inject('moviepilot:sdk')。
useCsxHostTheme(widgetRef, props.hostSdk);

const loading = ref(false);
const loaded = ref(false);
const error = ref("");
const refreshedAt = ref(0);
const overview = ref({runtime: {}, stats: []});
let refreshTimer = null;
let runtimeStream = null;
let runtimeStreamFailures = 0;
let runtimeStreamDisabled = false;

const attrs = computed(() => props.config?.attrs || {});
const dashboardType = computed(() => props.config?.key || attrs.value.dashboard || "overview");
const isCheckinDashboard = computed(() => dashboardType.value === "checkin");
const cardTitle = computed(() => attrs.value.title || "网盘订阅助手");
const cardSubtitle = computed(() => attrs.value.subtitle || "订阅任务与转存概览");
const cardFlat = computed(() => attrs.value.border === false);
const refreshSeconds = computed(() => {
  const value = Number(props.refreshInterval || attrs.value.refresh || 0);
  return Number.isFinite(value) ? value : 0;
})
const activeTaskCount = computed(
  () =>
    (overview.value.runtime?.tasks || []).filter((task) =>
      ["queued", "running", "stopping", "downloading", "transferring", "postprocessing"].includes(task.status),
    ).length,
)
// 3.9.15-dev.18：STRM 可见告警（只读运行时快照
// overview.runtime.strm_health；首页 widget 只取第一条 error 级
// 告警，无 error 时为 null、不渲染）。
const strmFirstError = computed(
  () => (overview.value.runtime?.strm_health?.alerts || []).find((alert) => alert?.level === "error") || null,
)
const statusColor = computed(() =>
  ["starting", "running"].includes(overview.value.runtime?.status)
    ? "primary"
    : overview.value.runtime?.status === "stopping"
      ? "warning"
      : "success",
)
const statusText = computed(() =>
  ["starting", "running"].includes(overview.value.runtime?.status)
    ? "正在运行"
    : overview.value.runtime?.status === "stopping"
      ? "正在停止"
      : "当前空闲",
)
const refreshedText = computed(() =>
  refreshedAt.value
    ? `更新于 ${new Date(refreshedAt.value).toLocaleTimeString("zh-CN", {
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
    })}`
    : "",
)

async function loadOverview() {
  if (isCheckinDashboard.value || !props.api?.get || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const result = await props.api.get("plugin/CloudSubscribeX/overview?include_runtime=false");
    if (!result?.success) throw new Error(result?.message || "获取数据失败");
    overview.value = {
      ...overview.value,
      ...(result.data || {}),
    }
    loaded.value = true;
    refreshedAt.value = Date.now();
  } catch (e) {
    error.value = e?.message || "获取数据失败";
  } finally {
    loading.value = false;
  }
}

function runtimeIsActive(value) {
  return (
    ["starting", "running", "stopping"].includes(value?.status) ||
    (value?.tasks || []).some((task) => ["queued", "running", "stopping", "downloading", "transferring", "postprocessing"].includes(task.status))
  )
}

function isPageVisible() {
  return document.visibilityState !== "hidden";
}

function clearRefreshTimer() {
  if (refreshTimer !== null) {
    window.clearTimeout(refreshTimer);
    refreshTimer = null;
  }
}

function closeRuntimeStream() {
  if (runtimeStream) {
    runtimeStream.close();
    runtimeStream = null;
  }
}

function stopAutoRefresh() {
  clearRefreshTimer();
  closeRuntimeStream();
}

function scheduleFallbackRefresh(delay = refreshSeconds.value * 1000) {
  clearRefreshTimer();
  if (refreshSeconds.value <= 0 || !isPageVisible()) return;
  refreshTimer = window.setTimeout(
    async () => {
      refreshTimer = null;
      await loadOverview();
      scheduleFallbackRefresh();
    },
    Math.max(1000, Number(delay) || 0),
  )
}

function openRuntimeStream() {
  if (runtimeStreamDisabled || runtimeStream || refreshSeconds.value <= 0) return false;
  const source = connectRuntimeStream("CloudSubscribeX", {
    onOpen() {
      runtimeStreamFailures = 0;
      clearRefreshTimer();
    },
    onRuntime(nextRuntime) {
      const wasActive = runtimeIsActive(overview.value.runtime);
      overview.value = {...overview.value, runtime: nextRuntime};
      loaded.value = true;
      refreshedAt.value = Date.now();
      if (wasActive && !runtimeIsActive(nextRuntime)) void loadOverview();
    },
    onError() {
      runtimeStreamFailures += 1;
      if (runtimeStreamFailures < 2) return;
      closeRuntimeStream();
      runtimeStreamDisabled = true;
      scheduleFallbackRefresh(1000);
    },
  })
  if (!source) return false;
  runtimeStream = source;
  return true;
}

function startAutoRefresh() {
  stopAutoRefresh();
  if (isCheckinDashboard.value || refreshSeconds.value <= 0 || !isPageVisible()) return;
  if (!openRuntimeStream()) scheduleFallbackRefresh();
}

function handleVisibilityChange() {
  if (!isPageVisible()) {
    stopAutoRefresh();
    return;
  }
  runtimeStreamDisabled = false;
  runtimeStreamFailures = 0;
  void loadOverview().finally(startAutoRefresh);
}

watch(refreshSeconds, () => {
  if (isCheckinDashboard.value) return;
  runtimeStreamDisabled = false;
  runtimeStreamFailures = 0;
  startAutoRefresh();
})

onMounted(() => {
  if (isCheckinDashboard.value) return;
  document.addEventListener("visibilitychange", handleVisibilityChange);
  void loadOverview().finally(startAutoRefresh);
})

onUnmounted(() => {
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  stopAutoRefresh();
})
</script>

<style scoped>
.cloud-dashboard {
  width: 100%;
  height: 100%;
  min-height: 0;
}

/* 原型 .card-head 的 h2 已是标题，不再另写 .dashboard-title；
   副标题（cardSubtitle）按原型首页不展示，保留 prop 兼容。 */
.cloud-dashboard .card,
.cloud-dashboard .card-in {
  height: 100%;
}

.cloud-dashboard .card-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
}

.dashboard-state {
  display: grid;
  min-height: 140px;
  place-items: center;
}

.dashboard-spinner {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: 3px solid var(--hair, rgba(15, 23, 42, 0.09));
  border-top-color: var(--blue-strong, #2eb8f0);
  animation: csx-spin 0.8s linear infinite;
}

@keyframes csx-spin {
  to { transform: rotate(360deg); }
}

.runtime-line {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 9px;
  padding: 8px 0 12px;
}

.runtime-mark {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--green, #34c759);
}

.runtime-mark--primary {
  background: var(--blue-strong, #2eb8f0);
  box-shadow: 0 0 0 5px rgba(46, 184, 240, 0.1);
}

.runtime-mark--warning {
  background: var(--amber, #ff9f0a);
}

.runtime-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
}

.runtime-copy strong,
.runtime-copy span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.runtime-copy strong {
  font-size: 0.875rem;
  color: var(--text, rgb(var(--v-theme-on-surface)));
}

.runtime-copy span {
  color: var(--text2, rgba(var(--v-theme-on-surface), 0.62));
  font-size: 0.75rem;
}

/* 3.9.15-dev.18：STRM 首条 error 告警（一行截断；无 error 时不渲染）。 */
.strm-error-line {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 0 10px;
}

.strm-error-msg {
  overflow: hidden;
  flex: 1 1 auto;
  min-width: 0;
  color: var(--text2, rgba(var(--v-theme-on-surface), 0.62));
  font-size: 0.75rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border-block: 1px solid var(--hair2, rgba(var(--v-border-color), var(--v-border-opacity)));
}

.metric-grid > div {
  min-width: 0;
  padding: 12px 8px;
  text-align: center;
}

.metric-grid > div + div {
  border-left: 1px solid var(--hair2, rgba(var(--v-border-color), var(--v-border-opacity)));
}

.metric-grid span,
.metric-grid strong {
  display: block;
}

.metric-grid span {
  color: var(--text2, rgba(var(--v-theme-on-surface), 0.62));
  font-size: 0.72rem;
}

.metric-grid strong {
  margin-top: 3px;
  color: var(--text, rgb(var(--v-theme-on-surface)));
  font-size: 1.1rem;
}

.dashboard-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  min-height: 40px;
  padding: 4px 12px;
  border-top: 1px solid var(--hair2, rgba(var(--v-border-color), var(--v-border-opacity)));
}

.dashboard-actions .spacer {
  flex: 1;
}

.dashboard-updated {
  color: var(--text3, rgba(var(--v-theme-on-surface), 0.42));
  font-size: 0.75rem;
}

@media (max-width: 600px) {
  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
