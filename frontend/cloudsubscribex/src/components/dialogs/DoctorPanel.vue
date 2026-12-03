<template>
  <!-- 插件体检面板：/doctor 数据。DoctorDialog.vue 是它的弹窗壳，
    DriveTab.vue 直接嵌本面板做驱动页卡片（同一份逻辑，不两处并存）。 -->
  <div class="doctor-panel">
    <div class="doctor-header d-flex align-center ga-2 px-4 py-3">
      <v-icon :icon="overallIcon" :color="overallColor" size="small" />
      <span class="doctor-title">插件体检</span>
      <v-chip v-if="checkedAt" size="x-small" variant="tonal" :color="overallColor">
        {{ overallText }}
      </v-chip>
      <v-spacer />
      <span v-if="checkedAt" class="doctor-meta">{{ checkedAt }} · {{ elapsedMs }} ms</span>
      <v-btn
        v-if="collapsible"
        :icon="collapsed ? 'mdi-chevron-down' : 'mdi-chevron-up'"
        variant="text"
        size="x-small"
        :aria-label="collapsed ? '展开体检结果' : '收起体检结果'"
        @click="collapsed = !collapsed" />
    </div>

    <div v-show="!collapsed || !collapsible" class="doctor-body">
      <div v-if="loading" class="doctor-loading">
        <v-progress-circular indeterminate size="20" width="2" />
        <span>正在逐项检查…</span>
      </div>
      <template v-else>
        <div v-if="error" class="doctor-error">{{ error }}</div>
        <div v-for="item in items" :key="item.key" :class="['doctor-row', `is-${item.status}`]">
          <span :class="['doctor-dot', `is-${item.status}`]" />
          <div class="doctor-row-body">
            <div class="doctor-row-head">
              <span class="doctor-name">{{ item.name }}</span>
              <span :class="['doctor-status', `is-${item.status}`]">{{ statusText(item.status) }}</span>
              <span class="doctor-ms">{{ item.ms }}ms</span>
            </div>
            <div class="doctor-detail">{{ item.detail }}</div>
            <div v-if="item.hint" class="doctor-hint">
              <v-icon icon="mdi-lightbulb-on-outline" size="12" />
              <span>{{ item.hint }}</span>
            </div>
          </div>
        </div>
        <div v-if="!items.length && !error" class="doctor-empty text-center text-medium-emphasis py-4">
          暂无体检结果，点“重新体检”开始检查。
        </div>
      </template>
    </div>

    <div v-show="!collapsed || !collapsible" class="doctor-actions d-flex align-center px-4 py-2">
      <span class="doctor-legend">
        <i class="doctor-dot is-ok" />正常
        <i class="doctor-dot is-warn" />注意
        <i class="doctor-dot is-error" />故障
        <i class="doctor-dot is-skip" />跳过
      </span>
      <v-spacer />
      <v-btn variant="text" size="small" :loading="loading" @click="run">重新体检</v-btn>
    </div>
  </div>
</template>

<script setup>
import {computed, onMounted, ref, watch} from "vue";

const props = defineProps({
  api: {type: [Object, Function], required: true},
  pluginId: { type: String, default: "CloudSubscribeX" },
  // 为 true 时挂载即跑一次（驱动页卡片激活时传 active）。
  autoRun: { type: Boolean, default: false },
  // #46 UI 修复：驱动页把体检默认收起，只留一行摘要，避免占满首屏。
  collapsible: { type: Boolean, default: false },
  defaultCollapsed: { type: Boolean, default: false },
});

const collapsed = ref(props.defaultCollapsed);

const loading = ref(false);
const error = ref("");
const items = ref([]);
const checkedAt = ref("");
const elapsedMs = ref(0);
const overall = ref("ok");

const STATUS_TEXT = {ok: "正常", warn: "注意", error: "故障", skip: "跳过"};
const statusText = (status) => STATUS_TEXT[status] || status;

const overallColor = computed(() => ({ok: "success", warn: "warning", error: "error"}[overall.value] || "success"));
const overallIcon = computed(() => ({
  ok: "mdi-check-decagram-outline",
  warn: "mdi-alert-outline",
  error: "mdi-close-octagon-outline",
}[overall.value] || "mdi-check-decagram-outline"));
const overallText = computed(() => ({ok: "全部正常", warn: "有需要注意的项", error: "有故障项"}[overall.value] || ""));

async function run() {
  loading.value = true;
  error.value = "";
  try {
    const result = await props.api.get(`plugin/${props.pluginId}/doctor`);
    if (result?.success === false) {
      error.value = result.message || "体检接口返回失败";
      items.value = [];
      return;
    }
    const data = result?.data || {};
    items.value = Array.isArray(data.items) ? data.items : [];
    checkedAt.value = data.checked_at || "";
    elapsedMs.value = data.elapsed_ms || 0;
    overall.value = data.overall || "ok";
  } catch (err) {
    error.value = `体检请求失败：${err?.message || err}`;
    items.value = [];
  } finally {
    loading.value = false;
  }
}

// 3.9.1：供驱动页“测试驱动”按钮调用——先展开再跑，让用户看到
// 结果；平时 run() 不改折叠态（驱动页默认收起，只留一行摘要）。
async function runAndExpand() {
  collapsed.value = false;
  return run();
}

defineExpose({run, runAndExpand})

watch(() => props.autoRun, (open) => {
  if (open && !items.value.length && !loading.value) run();
});
onMounted(() => {
  if (props.autoRun && !items.value.length) run();
});
</script>

<style scoped>
.doctor-header { border-bottom: 1px solid rgba(var(--v-border-color), var(--v-border-opacity)); }
.doctor-title { font-size: 15px; font-weight: 600; }
.doctor-meta { font-size: 11px; opacity: 0.6; }
.doctor-body { padding: 8px 0 !important; }
.doctor-loading { display: flex; align-items: center; gap: 10px; padding: 24px; font-size: 13px; opacity: 0.75; }
.doctor-error { margin: 8px 16px; padding: 8px 10px; border-radius: 6px; background: rgba(var(--v-theme-error), 0.1); color: rgb(var(--v-theme-error)); font-size: 12px; }
.doctor-empty { padding: 24px 16px; font-size: 13px; }
.doctor-row { display: flex; gap: 10px; padding: 9px 16px; align-items: flex-start; }
.doctor-row + .doctor-row { border-top: 1px solid rgba(var(--v-border-color), 0.5); }
.doctor-row-body { flex: 1; min-width: 0; }
.doctor-row-head { display: flex; align-items: center; gap: 8px; }
.doctor-name { font-size: 13px; font-weight: 600; }
.doctor-status { font-size: 11px; padding: 0 6px; border-radius: 4px; line-height: 17px; }
.doctor-ms { margin-left: auto; font-size: 10px; opacity: 0.45; font-variant-numeric: tabular-nums; }
.doctor-detail { font-size: 12px; opacity: 0.78; margin-top: 2px; word-break: break-all; }
.doctor-hint { display: flex; align-items: flex-start; gap: 4px; margin-top: 3px; font-size: 11px; color: rgb(var(--v-theme-warning)); }
.doctor-dot { width: 8px; height: 8px; border-radius: 50%; margin-top: 6px; flex: 0 0 auto; display: inline-block; }
.doctor-dot.is-ok, .doctor-status.is-ok { background: rgb(var(--v-theme-success)); }
.doctor-status.is-ok { color: #fff; }
.doctor-dot.is-warn, .doctor-status.is-warn { background: rgb(var(--v-theme-warning)); }
.doctor-status.is-warn { color: #000; }
.doctor-dot.is-error, .doctor-status.is-error { background: rgb(var(--v-theme-error)); }
.doctor-status.is-error { color: #fff; }
.doctor-dot.is-skip, .doctor-status.is-skip { background: rgba(var(--v-border-color), 0.9); }
.doctor-status.is-skip { color: rgba(var(--v-theme-on-surface), 0.7); }
.doctor-actions { border-top: 1px solid rgba(var(--v-border-color), var(--v-border-opacity)); }
.doctor-legend { display: flex; align-items: center; gap: 6px; font-size: 11px; opacity: 0.6; }
.doctor-legend .doctor-dot { margin-top: 0; margin-right: 2px; }
</style>
