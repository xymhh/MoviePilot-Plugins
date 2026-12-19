<!-- 网盘订阅仪表盘：侧栏唯一入口。
  3.8.1：包一层 CsxWindow 毛玻璃壳（与工作台首页同款顶栏 + 副标题），
  内层 DashboardPage 不再裸挂；启用计数改走 useModuleSwitchCounts
 （与工作台同一口径），此前这里从不下发 counts，功能格永久显示
  “—”占位——加载完成后必为真实状态。
  配置中心走与工作台同款 Config 页切换（3.9.13 起不再是弹窗）；“返回总览”回到插件主页。 -->
<template>
  <div :class="['app-page-dashboard-root', { 'is-host-dialog-page': isHostDialogPage, 'is-config-view': configView }]">
    <!-- 3.9.13：配置中心不再是 v-dialog 弹窗——CsxWindow 与 Config
      同级页切换（v-if/v-else），Config 以 :page-mode="true" 整页渲染。 -->
    <CsxWindow
      v-if="!configView"
      ref="csxWindowRef"
      title="网盘订阅助手"
      subtitle="点击任意状态或功能模块即可直达对应配置分组"
      :host-sdk="props.hostSdk"
      :on-close="isHostDialogPage ? closeHostDialog : null">
      <template #actions>
        <button type="button" class="btn subtle icon" :disabled="dashboardRefreshing" title="刷新状态" @click="refreshDashboard">
          <span class="btn-ico" v-html="ico('refresh')" />
        </button>
        <button type="button" class="btn primary sm" title="配置中心" @click="openConfig">
          <span class="btn-ico" v-html="ico('gear')" />
          <span>配置中心</span>
        </button>
      </template>
      <!-- 3.9.8：独立仪表盘入口底部 Dock，与工作台 Dock 同款四按钮 +
        “快捷任务栏”，接线与工作台同一批真动作（原型 §4.2）：手动整理 →
        L-5 确认 → POST /organize/execute；立即搜索 → 确认 →
        POST /sync/start；全量 STRM → L-6 确认 → POST /strm/full_scan；
        智能体检 → GET /doctor（DoctorDialog）。CsxWindow 本就支持
        #footer slot（有 slot 才渲染 footer）。 -->
      <template #footer>
        <button type="button" class="btn pink" @click="openManualOrganizeConfirm">
          手动网盘整理
        </button>
        <button type="button" class="btn tonal" @click="dashboardRef?.requestImmediateSearch?.()">
          立即搜索
        </button>
        <button
          type="button"
          class="btn subtle"
          :disabled="Boolean(dashboardRef?.fullStrmRunning)"
          @click="openFullSyncConfirm">
          全量生成STRM
        </button>
        <button type="button" class="btn subtle" @click="doctorVisible = true">
          智能体检
        </button>
        <span class="spacer" />
        <span class="dock-note">快捷任务栏</span>
      </template>
      <DashboardPage
        ref="dashboardRef"
        :api="api"
        :plugin-id="pluginId"
        :module-switch-counts="counts"
        :module-counts-ready="ready"
        @immediate-search="openImmediateSearchConfirm"
        @open-config="openConfig"
        @stop-all="notifyStopAll" />
    </CsxWindow>
    <!-- 3.9.13：配置页与工作台同级切换（见上方 CsxWindow 的 v-if）；
      v-else 必须紧跟 v-if 元素，故 Config 放在此处、确认框之前；
      @switch 是此前死掉的事件（侧栏开关转发），接回工作台首页。 -->
    <Config
      v-else
      :api="api"
      :plugin-id="pluginId"
      :initial-config="configData"
      :initial-section="configInitialSection"
      :initial-page="configInitialPage"
      :show-switch="false"
      :page-mode="true"
      @close="configView = false"
      @switch="backToOverview"
      @back-to-overview="backToOverview" />

    <ConfirmDialog
      v-model="searchConfirmVisible"
      title="立即搜索全部订阅"
      :loading="searchStarting"
      confirm-text="搜索全部"
      persistent
      @confirm="confirmImmediateSearch">
      确认立即搜索全部订阅？
    </ConfirmDialog>
    <ConfirmDialog
      v-model="organizeConfirmVisible"
      title="手动网盘整理"
      icon="mdi-folder-move-outline"
      icon-color="primary"
      confirm-text="确认执行"
      :loading="organizing"
      @confirm="confirmManualOrganize">
      <div class="mono">/Alist/影视/moviepilot/转存/</div>
      <div>整理在后台执行，本弹窗不会显示实时进度。</div>
    </ConfirmDialog>
    <ConfirmDialog
      v-model="fullSyncConfirmVisible"
      title="全量生成 STRM"
      icon="mdi-file-video-outline"
      icon-color="primary"
      confirm-text="开始全量同步"
      @confirm="confirmFullSync">
      将对媒体库全部目录执行一次全量 STRM 同步，缺失的会补齐、内容不一致的会重写。文件较多时耗时较长，任务在后台执行。
    </ConfirmDialog>
    <DoctorDialog v-model="doctorVisible" :api="api" :plugin-id="pluginId" />

    <div :class="['toast', { show: fallbackVisible }]" role="status">{{ fallbackMessage }}</div>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, ref } from "vue";
// 3.8.1：复刻主题进联邦图（见 src/theme.js；main.js 只覆盖本地预览）。
import "../theme.js";
import CsxWindow from "./CsxWindow.vue";
import DashboardPage from "./dashboard/DashboardPage.vue";
import { useModuleSwitchCounts } from "../composables/useModuleSwitchCounts.js";
import { useRuntimeData } from "../composables/useRuntimeData.js";
import { useCsxHostTheme } from "../composables/useCsxHostTheme.js";

const Config = defineAsyncComponent(() => import("./Config.vue"));
const ConfirmDialog = defineAsyncComponent(() => import("./dialogs/ConfirmDialog.vue"));
const DoctorDialog = defineAsyncComponent(() => import("./dialogs/DoctorDialog.vue"));

// 3.9.8：原型 P 对象描边 SVG（路径一字未改），顶栏按钮用；不再用 v-icon / mdi。
const ICONS = {
  refresh: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.8 3.8v4h-4"/>',
  gear: '<circle cx="12" cy="12" r="3.2"/><path d="M12 3.5v2.4M12 18.1v2.4M3.5 12h2.4M18.1 12h2.4M6 6l1.7 1.7M16.3 16.3L18 18M18 6l-1.7 1.7M7.7 16.3L6 18"/>',
};
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "dashboard" },
  onClose: { type: Function, default: null },
  // 3.8.5：宿主把官方 SDK v1 经 :host-sdk 传给联邦入口组件（见
  // PluginHostProps.hostSdk）；主题同步改走 SDK 的 environment 能力。
  hostSdk: { type: Object, default: null },
});

// 3.8.5：本页无 scope 根，显式 hostSdk 优先于 inject('moviepilot:sdk')，
// SDK 订阅仍由模块级单例建立一次。3.9.13：调用保留（入口须自己挂主题
// 同步，不靠 CsxWindow 子组件），只删 dialogContentClass 解构——它只
// 为已删的 v-dialog content-class 绑定取值。
useCsxHostTheme(null, props.hostSdk);

const api = props.api;
const pluginId = props.pluginId;
const isHostDialogPage = computed(() => typeof props.onClose === "function");

function closeHostDialog() {
  try {
    props.onClose?.();
  } catch (e) {
    console.warn("关闭插件页失败", e);
  }
}

const dashboardRef = ref(null);
const csxWindowRef = ref(null);
const fallbackVisible = ref(false);
const fallbackMessage = ref("");
const fallbackType = ref("success");

let fallbackTimer = null;
function notify(text, type = "success") {
  fallbackMessage.value = text;
  fallbackType.value = ["success", "info", "warning", "error"].includes(type) ? type : "success";
  fallbackVisible.value = true;
  // 原型 .toast 2600ms 后消失（v-snackbar 原先自带 timeout）。
  if (fallbackTimer) clearTimeout(fallbackTimer);
  fallbackTimer = setTimeout(() => {
    fallbackVisible.value = false;
  }, 2600);
}

// 3.8.1：启用计数（工作台同一口径），否则功能格永久“—”。
const { counts, ready, load } = useModuleSwitchCounts(api, pluginId);
onMounted(() => {
  void load();
});

const dashboardRefreshing = computed(() => Boolean(dashboardRef.value?.refreshing));
function refreshDashboard() {
  dashboardRef.value?.refreshAll?.();
}

// 3.9.8 Dock 真动作（与工作台同款，原型 §4.2）：手动整理 → L-5 确认 →
// POST /organize/execute；全量 STRM → L-6 确认 → fullStrm；智能体检 →
// DoctorDialog。独立入口不加载 tabConfig，转存目录用默认路径展示
// （工作台用 tabConfig.organize_staging_path 的真实值）。
const organizeConfirmVisible = ref(false);
const organizing = ref(false);
function openManualOrganizeConfirm() {
  organizeConfirmVisible.value = true;
}
async function confirmManualOrganize() {
  if (organizing.value) return;
  organizing.value = true;
  try {
    const response = await api.post(`plugin/${pluginId}/organize/execute`, {});
    if (response?.success === false) throw new Error(response?.message || "手动整理失败");
    organizeConfirmVisible.value = false;
    notify(response?.message || "已启动，正在后台执行，进度看日志");
  } catch (e) {
    notify(e?.message || "手动整理失败", "error");
  } finally {
    organizing.value = false;
  }
}
const fullSyncConfirmVisible = ref(false);
function openFullSyncConfirm() {
  fullSyncConfirmVisible.value = true;
}
async function confirmFullSync() {
  fullSyncConfirmVisible.value = false;
  await dashboardRef.value?.fullStrm?.();
}
const doctorVisible = ref(false);

// 立即搜索：与工作台同款确认框 + startSync；停止全部不在独立入口提供
//（无任务管理视图），点按只给提示，不静默失效。
const searchConfirmVisible = ref(false);
const searchStarting = ref(false);
const { startSync } = useRuntimeData(api, notify, pluginId);
function openImmediateSearchConfirm() {
  searchConfirmVisible.value = true;
}
async function confirmImmediateSearch() {
  if (searchStarting.value) return;
  searchStarting.value = true;
  try {
    const success = await startSync();
    if (success) searchConfirmVisible.value = false;
  } finally {
    searchStarting.value = false;
  }
}
function notifyStopAll() {
  notify("停止任务请到插件主页的进行中任务卡操作", "info");
}

// 配置中心：与工作台同款页切换；返回总览回到插件主页。
const configView = ref(false);
const configLoading = ref(false);
const configData = ref({});
// 3.9.8：target = 首页格子/系统状态行指名的 {section, page}（原型
// openConfig(sec, page)）。经 initial-section/initial-page 直传
// Config.vue 深链（Config 内做 sec|page → 分组/子页映射与非法值回落）。
const configInitialSection = ref("");
const configInitialPage = ref("");
async function openConfig(target) {
  if (configLoading.value) return;
  configInitialSection.value = String(target?.section || "");
  configInitialPage.value = String(target?.page || "");
  configLoading.value = true;
  try {
    const response = await api.get(`plugin/form/${props.pluginId}`);
    const data = response?.data?.model ? response.data : response;
    if (!data?.model || typeof data.model !== "object") {
      throw new Error("未能读取当前插件配置");
    }
    configData.value = JSON.parse(JSON.stringify(data.model));
    configView.value = true;
  } catch (error) {
    notify(error.message || "加载配置失败", "error");
  } finally {
    configLoading.value = false;
  }
}
function backToOverview() {
  configView.value = false;
  try {
    window.location.hash = "/plugin-app/CloudSubscribeX/main";
  } catch (_) {
    // hash 跳转不可用时忽略，只关配置页。
  }
}
</script>

<style scoped>
/* 宿主 dialog 内容盒可能只报告几像素高度，根节点不能依赖
   height:100% 链。明确给出视口兜底高度：减去宿主 chrome 后约 92% 视口，
   并以 min-height 保底，避免 dev.12 的 5px 细横条再次出现。 */
.app-page-dashboard-root {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: calc(100dvh - 56px);
  min-height: 92dvh;
  max-height: 100dvh;
  max-width: 100%;
  min-width: 0;
  overflow: hidden;
  padding: 0;
}

/* 移动端插件根直接覆盖整个动态视口，不扣宿主顶栏高度。 */
@media (max-width: 960px) {
  .app-page-dashboard-root {
    height: 100dvh;
    min-height: 100dvh;
    max-height: 100dvh;
  }
}

.app-page-dashboard-root > .csx-window,
.app-page-dashboard-root > .cloud-subscribe-config {
  flex: 1 1 0;
  min-width: 0;
  min-height: 0;
}

/* 顶栏按钮里的原型 SVG 图标（.btn svg 在原型 CSS 里是 15px；这里
   的 svg 包在 span.btn-ico 里，补一层同尺寸约束）。 */
.btn-ico {
  display: inline-flex;
  flex: none;
}
.btn-ico svg {
  width: 15px;
  height: 15px;
}

/* MP 弹窗的 24px 外边距属于宿主内容盒，不在插件里重复计算；根节点
   已按上面的 100% 跟随内容盒。保留 is-host-dialog-page 这个类只为兼容
   宿主传参与现有 DOM，不再用它改变高度。 */
</style>
