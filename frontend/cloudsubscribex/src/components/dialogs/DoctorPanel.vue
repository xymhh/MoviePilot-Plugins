<!-- 3.9.8：插件体检面板——复刻原型卡片/行形态（.card-head 渐变头 +
  .irow + .badge），不再用 Vuetify 组件。数据走 GET /doctor。
  DoctorDialog.vue 是它的弹窗壳，DriveTab.vue 直接嵌本面板做驱动页
  卡片（同一份逻辑，不两处并存）。props 与 run/runAndExpand 暴露不变。 -->
<template>
  <div class="doctor-panel">
    <div class="card-head">
      <span class="ci">{{ overallIconText }}</span>
      <h2>插件体检</h2>
      <span v-if="checkedAt" :class="['badge', overallBadgeClass]">{{ overallText }}</span>
      <span v-if="checkedAt" class="doctor-meta">{{ checkedAt }} · {{ elapsedMs }} ms</span>
      <button
        v-if="collapsible"
        type="button"
        class="btn ghost icon sm"
        :aria-label="collapsed ? '展开体检结果' : '收起体检结果'"
        @click="collapsed = !collapsed">
        {{ collapsed ? "⌄" : "⌃" }}
      </button>
    </div>

    <div v-show="!collapsed || !collapsible" class="card-body flush doctor-body">
      <div v-if="loading" class="doctor-loading">
        <div class="progress"><i class="indeterminate" /></div>
        <span>正在逐项检查…</span>
      </div>
      <template v-else>
        <div v-if="error" class="banner error flat">{{ error }}</div>
        <div v-for="item in items" :key="item.key" class="irow">
          <span :class="['doctor-dot', `is-${item.status}`]" />
          <div class="doctor-row-body">
            <div class="doctor-row-head">
              <span class="doctor-name">{{ item.name }}</span>
              <span :class="['badge', statusBadgeClass(item.status)]">{{ statusText(item.status) }}</span>
              <span class="doctor-ms">{{ item.ms }}ms</span>
            </div>
            <div class="doctor-detail">{{ item.detail }}</div>
            <div v-if="item.hint" class="doctor-hint">
              <span>提示：{{ item.hint }}</span>
            </div>
          </div>
        </div>
        <div v-if="!items.length && !error" class="doctor-empty">
          暂无体检结果，点“重新体检”开始检查。
        </div>
      </template>
    </div>

    <div v-show="!collapsed || !collapsible" class="doctor-actions">
      <span class="doctor-legend">
        <i class="doctor-dot is-ok" />正常
        <i class="doctor-dot is-warn" />注意
        <i class="doctor-dot is-error" />故障
        <i class="doctor-dot is-skip" />跳过
      </span>
      <span class="spacer" />
      <button type="button" class="btn ghost sm" :disabled="loading" @click="run">
        {{ loading ? "检查中…" : "重新体检" }}
      </button>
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
const STATUS_BADGE = {ok: "green", warn: "amber", error: "red", skip: "neutral"};
const statusBadgeClass = (status) => STATUS_BADGE[status] || "neutral";

const overallBadgeClass = computed(() => STATUS_BADGE[overall.value] || "green");
const overallIconText = computed(() => ({ok: "✓", warn: "!", error: "✕"}[overall.value] || "✓"));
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
.doctor-panel .card-head h2 {
  flex: none;
}
.doctor-meta {
  font-size: 0.72rem;
  color: var(--text3);
  margin-left: auto;
  white-space: nowrap;
}
.doctor-body {
  padding: 0;
}
.doctor-loading {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 24px 16px;
  font-size: 0.82rem;
  color: var(--text2);
}
.doctor-loading .progress {
  width: 100%;
}
.doctor-loading .progress > i.indeterminate {
  width: 40% !important;
  animation: csx-doctor-indeterminate 1.4s ease-in-out infinite alternate;
}
@keyframes csx-doctor-indeterminate {
  from { margin-left: 0; }
  to { margin-left: 60%; }
}
.doctor-error {
  margin: 8px 16px;
}
.doctor-empty {
  padding: 24px 16px;
  font-size: 0.82rem;
  color: var(--text2);
  text-align: center;
}
.doctor-panel .irow {
  align-items: flex-start;
}
.doctor-row-body {
  flex: 1;
  min-width: 0;
}
.doctor-row-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.doctor-name {
  font-size: 0.84rem;
  font-weight: 620;
}
.doctor-ms {
  margin-left: auto;
  font-size: 0.72rem;
  color: var(--text3);
  font-variant-numeric: tabular-nums;
}
.doctor-detail {
  font-size: 0.78rem;
  color: var(--text2);
  margin-top: 2px;
  word-break: break-all;
  line-height: 1.55;
}
.doctor-hint {
  margin-top: 3px;
  font-size: 0.76rem;
  color: var(--amber);
}
.doctor-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-top: 6px;
  flex: 0 0 auto;
  display: inline-block;
  background: var(--seg-bg);
}
.doctor-dot.is-ok { background: var(--green); }
.doctor-dot.is-warn { background: var(--amber); }
.doctor-dot.is-error { background: var(--red); }
.doctor-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  border-top: 1px solid var(--hair2);
}
.doctor-actions .spacer {
  flex: 1;
}
.doctor-legend {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.72rem;
  color: var(--text3);
}
.doctor-legend .doctor-dot {
  margin-top: 0;
  margin-right: 2px;
}
</style>
