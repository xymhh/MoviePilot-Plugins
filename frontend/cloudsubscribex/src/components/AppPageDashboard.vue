<!-- 网盘订阅仪表盘：侧栏唯一入口。
  3.8.1：包一层 CsxWindow 毛玻璃壳（与工作台首页同款顶栏 + 副标题），
  内层 DashboardPage 不再裸挂；启用计数改走 useModuleSwitchCounts
 （与工作台同一口径），此前这里从不下发 counts，功能格永久显示
  “—”占位——加载完成后必为真实状态。
  配置中心走与工作台同款 Config 弹窗；“返回总览”回到插件主页。 -->
<template>
  <div :class="['app-page-dashboard-root', { 'is-host-dialog-page': isHostDialogPage }]">
    <CsxWindow
      ref="csxWindowRef"
      title="网盘订阅助手"
      subtitle="点击任意状态或功能模块即可直达对应配置分组"
      :host-sdk="props.hostSdk"
      :on-close="isHostDialogPage ? closeHostDialog : null">
      <template #actions>
        <button type="button" class="btn subtle sm" :disabled="dashboardRefreshing" title="刷新状态" @click="refreshDashboard">
          <span class="btn-ico" v-html="ico('refresh')" />
          <span>刷新状态</span>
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

    <v-dialog v-model="configVisible" attach="body" max-width="62rem" :fullscreen="isMobile" class="config-dialog" :content-class="dialogContentClass">
      <Config
        v-if="configVisible"
        :api="api"
        :initial-config="configData"
        :initial-section="configInitialSection"
        :initial-page="configInitialPage"
        :show-switch="false"
        @close="configVisible = false"
        @back-to-overview="backToOverview" />
    </v-dialog>
    <div :class="['toast', { show: fallbackVisible }]" role="status">{{ fallbackMessage }}</div>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, ref } from "vue";
import { useDisplay } from "vuetify";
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

// 3.8.5：本页无 scope 根（只拿 dialogContentClass），显式 hostSdk 优先于
// inject('moviepilot:sdk')，SDK 订阅仍由模块级单例建立一次。
const { dialogContentClass } = useCsxHostTheme(null, props.hostSdk);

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

const display = useDisplay();
// 3.9.11：配置弹窗全屏断点 xs（<600px）→ smAndDown（<960px），与
// PluginWorkbench 同改、与宿主 PluginConfigDialog 的 !mdAndUp 对齐；
// 只有全屏模式下 Vuetify 才给 .v-overlay__content overflow-y:auto，
// 600–960px 档否则无滚动体（见 Config.vue 末尾 ≤960px 块）。
// >960px 桌面端不动。
const isMobile = computed(() => display.smAndDown.value || (typeof window !== "undefined" && window.innerWidth <= 960));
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

// 配置中心：与工作台同款弹窗；返回总览回到插件主页。
const configVisible = ref(false);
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
    configVisible.value = true;
  } catch (error) {
    notify(error.message || "加载配置失败", "error");
  } finally {
    configLoading.value = false;
  }
}
function backToOverview() {
  configVisible.value = false;
  try {
    window.location.hash = "/plugin-app/CloudSubscribeX/main";
  } catch (_) {
    // hash 跳转不可用时忽略，只关弹窗。
  }
}
</script>

<style scoped>
/* 3.8.1：与 AppPage 同款高度约束（宿主顶栏 64px；弹窗模式整屏），
   让 .csx-window 的 height:100% 有据可依。 */
.app-page-dashboard-root {
  height: calc(100dvh - 64px);
  max-height: calc(100dvh - 64px);
  min-height: 0;
  padding: 0;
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

/* 3.8.3：宿主弹窗模式的根高度——与 AppPage.vue 同一根因：宿主弹窗
   （Vuetify v-dialog）上下各有 24px 边距，内容盒只有 100dvh - 48px；
   此前 100dvh 会高出 48px、多出的部分被弹窗裁掉，窗口底部的 Dock
   正好落在被裁区里（见 AppPage.vue 注释的 3.8.2 真机量测）。 */
.app-page-dashboard-root.is-host-dialog-page {
  height: calc(100dvh - 48px);
  max-height: calc(100dvh - 48px);
}
</style>
