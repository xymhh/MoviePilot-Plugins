<!-- 3.9.10：签到 widget 按复刻原型重写（与 Dashboard.vue 同款）：
  .card > .card-in > .card-head（calendar 图标 + 标题 + 状态徽章）
  > .card-body（今日签到行 + 4 格数值 + 渠道列表 + 7 日圆点）
  > 底部刷新行。不再用 v-card / v-avatar / v-icon / v-chip /
  v-alert / v-divider / v-btn / v-spacer / v-tooltip，改原型
  .btn/.badge/.banner 类 + 原型 P 对象描边 SVG；加载态用与
  Dashboard.vue 同款 CSS spinner；7 日圆点提示改 title 属性。
  数据逻辑一字未动：checkin/overview?days=7 + 定时刷新，
  props（api/config/allowRefresh/refreshInterval/pluginId）全保留。
  根节点仍挂 .csx-scope 并同步宿主主题（见 useCsxHostTheme）。 -->
<template>
  <div ref="scopeRef" class="checkin-dashboard csx-scope">
    <div class="card">
      <div class="card-in">
        <div class="card-head">
          <span class="ci" v-html="ico('calendar')" />
          <h2>{{ cardTitle }}</h2>
          <span :class="['badge', overallBadgeClass]">{{ overallStatus.label }}</span>
        </div>
        <div class="card-body">
          <div v-if="loading && !loaded" class="checkin-dashboard-state">
            <span class="checkin-spinner" />
          </div>
          <div v-else-if="error" class="banner error flat">{{ error }}</div>
          <template v-else-if="loaded">
            <div class="checkin-summary-line">
              <div>
                <strong>{{ summary.today_success || 0 }}/{{ summary.ready || 0 }}</strong>
                <span>今日签到</span>
              </div>
              <small>{{ scheduleText }}</small>
            </div>

            <div class="checkin-metric-grid">
              <div>
                <span>可用渠道</span>
                <strong>{{ summary.ready || 0 }}</strong>
              </div>
              <div>
                <span>今日成功</span>
                <strong class="num-pos">{{ summary.today_success || 0 }}</strong>
              </div>
              <div>
                <span>今日积分</span>
                <strong :class="numberTone(summary.today_points)">
                  {{ signedNumber(summary.today_points) }}
                </strong>
              </div>
              <div>
                <span>转盘净积分</span>
                <strong :class="numberTone(summary.lottery_net_points)">
                  {{ signedNumber(summary.lottery_net_points) }}
                </strong>
              </div>
            </div>

            <div v-if="channels.length" class="checkin-channel-list">
              <div v-for="channel in channels" :key="channel.provider" class="checkin-channel">
                <div class="checkin-channel-head">
                  <span class="checkin-channel-ico" v-html="ico(channelIcon(channel))" />
                  <div class="checkin-channel-copy">
                    <strong>{{ channel.provider_name }}</strong>
                    <span>{{ channelMeta(channel) }}</span>
                  </div>
                  <span :class="['badge', statusBadgeClass(channel.status?.tone)]">
                    {{ channel.status?.label || "未知" }}
                  </span>
                </div>

                <div class="checkin-channel-detail">
                  <span>{{ balanceText(channel) }}</span>
                  <span>{{ pointsText(channel) }}</span>
                  <span v-if="lotteryText(channel)">{{ lotteryText(channel) }}</span>
                </div>

                <div class="checkin-mini-timeline">
                  <span
                    v-for="day in displayTimeline(channel)"
                    :key="day.date"
                    :title="`${day.date} · ${day.label}`"
                    class="checkin-day-dot"
                    :class="`checkin-day-dot--${day.status || 'pending'}`" />
                </div>
              </div>
            </div>
            <div v-else class="checkin-dashboard-empty">暂无签到渠道</div>
          </template>
        </div>

        <div v-if="allowRefresh" class="checkin-dashboard-actions">
          <span class="checkin-updated">
            {{ refreshedText || "等待更新" }}
          </span>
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
  </div>
</template>

<script setup>
import {computed, onMounted, onUnmounted, ref, watch} from "vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";

// 3.8.2：签到 widget 可直接挂在 MP 首页（Dashboard expose，无 CsxWindow），
// 根节点自己挂 .csx-scope 并同步宿主主题，否则整卡拿宿主 Vuetify 主题色。
const scopeRef = ref(null);
useCsxHostTheme(scopeRef);

// 原型 P 对象描边 SVG，路径一字未改；本 widget 只用 calendar / refresh / checkc。
const ICONS = {
  calendar: '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 9.5h16M8.5 3.5v3.5M15.5 3.5v3.5"/><path d="M8.5 13.5l2.5 2.5 4.5-5"/>',
  refresh: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.8 3.8v4h-4"/>',
  checkc: '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 12.2l2.5 2.5 4.8-5.2"/>',
};
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}

// 渠道图标：后端 checkin/overview 不下发 icon 字段（channel.icon 恒为
// 空，旧版退回 mdi-calendar-check-outline）；mdi 名按此映射到原型图标。
function channelIcon(channel) {
  return String(channel?.icon || "").includes("calendar") ? "calendar" : "checkc";
}

const props = defineProps({
  api: {type: Object, default: () => ({})},
  config: {type: Object, default: () => ({attrs: {}})},
  allowRefresh: {type: Boolean, default: true},
  refreshInterval: {type: Number, default: 0},
  pluginId: {type: String, default: "CloudSubscribeX"},
})

const loading = ref(false);
const loaded = ref(false);
const error = ref("");
const refreshedAt = ref(0);
const overview = ref({summary: {}, schedule: {}, channels: []});
let refreshTimer = null;

const attrs = computed(() => props.config?.attrs || {});
const cardTitle = computed(() => attrs.value.title || "签到概览");
// 原型卡头不展示副标题，保留 prop 兼容（Dashboard.vue 同款做法）。
const cardSubtitle = computed(() => attrs.value.subtitle || "多渠道每日签到与积分");
const cardFlat = computed(() => attrs.value.border === false);
const refreshSeconds = computed(() => {
  const value = Number(props.refreshInterval || attrs.value.refresh || 0);
  return Number.isFinite(value) ? value : 0;
})
const summary = computed(() => overview.value.summary || {});
const channels = computed(() => overview.value.channels || []);
const overallStatus = computed(() => {
  if (overview.value.running) return {label: "签到中", color: "primary"};
  if (!summary.value.ready) return {label: "未配置", color: "warning"};
  if (summary.value.today_failed) return {label: "有失败", color: "error"};
  if (summary.value.today_success >= summary.value.ready) {
    return {label: "今日完成", color: "success"};
  }
  return {label: "待签到", color: "warning"};
})
// 3.9.10：总体状态徽章改原型 .badge（Vuetify 色名 → 原型徽章类）。
const overallBadgeClass = computed(
  () =>
    ({
      primary: "blue",
      success: "green",
      warning: "amber",
      error: "red",
    })[overallStatus.value.color] || "neutral",
)
const scheduleText = computed(() => {
  const schedule = overview.value.schedule || {};
  if (!schedule.auto_retry) return "失败后不自动重试";
  return `失败自动重试 ${schedule.retry_count || 0} 次`;
})
const refreshedText = computed(() =>
  refreshedAt.value
    ? `更新于 ${new Date(refreshedAt.value).toLocaleTimeString("zh-CN", {
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
    })}`
    : "",
)

function signedNumber(value) {
  const number = Number(value || 0);
  return `${number > 0 ? "+" : ""}${number}`;
}

function numberTone(value) {
  const number = Number(value || 0);
  if (number > 0) return "num-pos";
  if (number < 0) return "num-neg";
  return "num-zero";
}

// 3.9.10：渠道状态徽章改原型 .badge（旧版返回 Vuetify 色名给 v-chip）。
function statusBadgeClass(tone) {
  return (
    {
      success: "green",
      error: "red",
      warning: "amber",
      pending: "neutral",
      disabled: "neutral",
    }[tone] || "neutral"
  )
}

function modeLabel(mode) {
  return {gambler: "赌狗签到", lucky: "运气签到"}[mode] || "普通签到";
}

function channelMeta(channel) {
  const executedAt = channel.today?.executed_at || channel.latest?.executed_at;
  if (!executedAt) return modeLabel(channel.mode);
  const date = new Date(executedAt);
  const time = Number.isNaN(date.getTime())
    ? String(executedAt)
    : date.toLocaleTimeString("zh-CN", {
        hour12: false,
        hour: "2-digit",
        minute: "2-digit",
    })
  return `${modeLabel(channel.mode)} · ${time}`;
}

function balanceText(channel) {
  const value = channel.today?.points_after ?? channel.latest?.points_after;
  return value === null || value === undefined ? "余额 —" : `余额 ${value}`;
}

function pointsText(channel) {
  const value = channel.today?.points_change;
  return value === null || value === undefined ? "今日积分 —" : `今日积分 ${signedNumber(value)}`;
}

function lotteryText(channel) {
  const record = channel.today;
  if (!record?.lottery_target_count) return "";
  return `转盘 ${record.lottery_executed || 0}/${record.lottery_target_count}`;
}

function displayTimeline(channel) {
  return [...(channel.timeline || [])].reverse();
}

async function loadOverview() {
  if (!props.api?.get || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const result = await props.api.get(`plugin/${props.pluginId}/checkin/overview?days=7`);
    if (!result?.success) throw new Error(result?.message || "获取签到数据失败");
    overview.value = result.data || {summary: {}, schedule: {}, channels: []};
    loaded.value = true;
    refreshedAt.value = Date.now();
  } catch (e) {
    error.value = e?.message || "获取签到数据失败";
  } finally {
    loading.value = false;
  }
}

function clearRefreshTimer() {
  if (refreshTimer !== null) {
    window.clearTimeout(refreshTimer);
    refreshTimer = null;
  }
}

function scheduleRefresh() {
  clearRefreshTimer();
  if (refreshSeconds.value <= 0 || document.visibilityState === "hidden") return;
  refreshTimer = window.setTimeout(
    async () => {
      refreshTimer = null;
      await loadOverview();
      scheduleRefresh();
    },
    Math.max(1000, refreshSeconds.value * 1000),
  )
}

function handleVisibilityChange() {
  if (document.visibilityState === "hidden") {
    clearRefreshTimer();
    return;
  }
  void loadOverview().finally(scheduleRefresh);
}

watch(refreshSeconds, scheduleRefresh);

onMounted(() => {
  document.addEventListener("visibilitychange", handleVisibilityChange);
  void loadOverview().finally(scheduleRefresh);
})

onUnmounted(() => {
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  clearRefreshTimer();
})
</script>

<style scoped>
.checkin-dashboard,
.checkin-dashboard .card,
.checkin-dashboard .card-in {
  width: 100%;
  height: 100%;
  min-height: 0;
}

/* 原型 .card-body 是固定内边距；本 widget 的卡体是唯一滚动区
   （Dashboard.vue 同款：flex:1 + min-height:0 + overflow-y:auto）。 */
.checkin-dashboard .card-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
}

.checkin-dashboard-state {
  display: grid;
  min-height: 140px;
  place-items: center;
}

/* 与 Dashboard.vue 同款 CSS spinner（不用 v-progress-circular）。 */
.checkin-spinner {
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

.checkin-summary-line {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 0 12px;
}

.checkin-summary-line > div {
  display: flex;
  align-items: baseline;
  gap: 7px;
}

.checkin-summary-line strong {
  font-size: 1.45rem;
  line-height: 1;
}

.checkin-summary-line span,
.checkin-summary-line small {
  color: var(--text2, rgba(15, 23, 42, 0.62));
  font-size: 0.72rem;
}

.checkin-metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border-block: 1px solid var(--hair2, rgba(15, 23, 42, 0.06));
}

.checkin-metric-grid > div {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
  padding: 10px 5px;
  text-align: center;
}

.checkin-metric-grid > div + div {
  border-left: 1px solid var(--hair2, rgba(15, 23, 42, 0.06));
}

.checkin-metric-grid span {
  overflow: hidden;
  color: var(--text2, rgba(15, 23, 42, 0.62));
  font-size: 0.68rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.checkin-metric-grid strong {
  font-size: 1rem;
}

/* 积分正负着色（原型 token，不用 Vuetify text-success/text-error）。 */
.num-pos {
  color: var(--green, #34c759);
}

.num-neg {
  color: var(--red, #ff3b30);
}

.num-zero {
  color: var(--text2, rgba(15, 23, 42, 0.62));
}

.checkin-channel-list {
  display: flex;
  flex-direction: column;
  padding-top: 6px;
}

.checkin-channel {
  padding: 10px 0;
}

.checkin-channel + .checkin-channel {
  border-top: 1px solid var(--hair2, rgba(15, 23, 42, 0.06));
}

.checkin-channel-head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
}

.checkin-channel-ico {
  display: inline-flex;
  flex: none;
  width: 28px;
  height: 28px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: rgba(46, 184, 240, 0.14);
  color: var(--ink-blue, #0369a1);
}

.checkin-channel-ico svg {
  width: 16px;
  height: 16px;
}

.checkin-channel-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
}

.checkin-channel-copy strong,
.checkin-channel-copy span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.checkin-channel-copy strong {
  font-size: 0.82rem;
}

.checkin-channel-copy span,
.checkin-channel-detail {
  color: var(--text2, rgba(15, 23, 42, 0.62));
  font-size: 0.68rem;
}

.checkin-channel-detail {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding: 7px 0 6px 36px;
}

.checkin-mini-timeline {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 7px;
  padding-left: 36px;
}

.checkin-day-dot {
  width: 9px;
  height: 9px;
  border: 1px solid var(--hair, rgba(15, 23, 42, 0.09));
  border-radius: 50%;
  background: var(--inset, rgba(15, 23, 42, 0.045));
}

.checkin-day-dot--success,
.checkin-day-dot--already {
  border-color: rgba(52, 199, 89, 0.48);
  background: var(--green, #34c759);
}

.checkin-day-dot--failed {
  border-color: rgba(255, 59, 48, 0.48);
  background: var(--red, #ff3b30);
}

.checkin-day-dot--retry {
  border-color: rgba(255, 159, 10, 0.52);
  background: var(--amber, #ff9f0a);
}

.checkin-day-dot--pending {
  border-color: rgba(46, 184, 240, 0.36);
  background: rgba(46, 184, 240, 0.18);
}

.checkin-day-dot--disabled,
.checkin-day-dot--unconfigured {
  opacity: 0.36;
}

.checkin-dashboard-empty {
  display: grid;
  min-height: 120px;
  place-items: center;
  color: var(--text2, rgba(15, 23, 42, 0.62));
  font-size: 0.78rem;
}

/* 与 Dashboard.vue 的 .dashboard-actions 同款底部刷新行。 */
.checkin-dashboard-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  min-height: 40px;
  padding: 4px 12px;
  border-top: 1px solid var(--hair2, rgba(15, 23, 42, 0.06));
}

.checkin-dashboard-actions .spacer {
  flex: 1;
}

.checkin-updated {
  color: var(--text3, rgba(15, 23, 42, 0.42));
  font-size: 0.75rem;
}

@media (max-width: 520px) {
  .checkin-metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .checkin-metric-grid > div:nth-child(3) {
    border-left: 0;
    border-top: 1px solid var(--hair2, rgba(15, 23, 42, 0.06));
  }

  .checkin-metric-grid > div:nth-child(4) {
    border-top: 1px solid var(--hair2, rgba(15, 23, 42, 0.06));
  }
}
</style>
