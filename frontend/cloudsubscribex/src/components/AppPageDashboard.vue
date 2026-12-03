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
        <button type="button" class="csx-btn csx-btn--subtle csx-btn--sm" :disabled="dashboardRefreshing" title="刷新状态" @click="refreshDashboard">
          <v-icon size="16" icon="mdi-refresh" />
          <span>刷新状态</span>
        </button>
        <button type="button" class="csx-btn csx-btn--primary csx-btn--sm" title="配置中心" @click="openConfig">
          <v-icon size="16" icon="mdi-cog-outline" />
          <span>配置中心</span>
        </button>
      </template>
      <!-- 3.9.6 P0-7：独立仪表盘入口补底部 Dock，与工作台 Dock 同款四按钮 +
        “快捷任务栏”，接线用同一批 handler（navTo / requestImmediateSearch /
        fullStrm），不另写一套。CsxWindow 本就支持 #footer slot（有 slot 才
        渲染 footer），本文件无需改 CsxWindow.vue。 -->
      <template #footer>
        <button type="button" class="csx-btn csx-btn--pink" @click="goWorkbenchTab('organize')">
          <v-icon size="16" icon="mdi-folder-move-outline" />
          <span>手动网盘整理</span>
        </button>
        <button type="button" class="csx-btn csx-btn--tonal" @click="dashboardRef?.requestImmediateSearch?.()">
          <v-icon size="16" icon="mdi-magnify" />
          <span>立即搜索</span>
        </button>
        <button
          type="button"
          class="csx-btn csx-btn--subtle"
          :disabled="Boolean(dashboardRef?.fullStrmRunning)"
          @click="dashboardRef?.fullStrm?.()">
          <v-icon size="16" icon="mdi-file-video-outline" />
          <span>全量生成STRM</span>
        </button>
        <button type="button" class="csx-btn csx-btn--subtle" @click="goWorkbenchTab('drive')">
          <v-icon size="16" icon="mdi-heart-pulse" />
          <span>智能体检</span>
        </button>
        <span class="csx-spacer" />
        <span class="csx-dock-note">快捷任务栏</span>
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
    <v-dialog v-model="configVisible" attach="body" max-width="62rem" :fullscreen="isMobile" class="config-dialog" :content-class="dialogContentClass">
      <Config
        v-if="configVisible"
        :api="api"
        :initial-config="configData"
        :show-switch="false"
        @close="configVisible = false"
        @back-to-overview="backToOverview" />
    </v-dialog>
    <v-snackbar v-model="fallbackVisible" :color="fallbackType" location="top" timeout="3000">
      {{ fallbackMessage }}
    </v-snackbar>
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
const isMobile = computed(() => display.xs.value);
const dashboardRef = ref(null);
const csxWindowRef = ref(null);
const fallbackVisible = ref(false);
const fallbackMessage = ref("");
const fallbackType = ref("success");

function notify(text, type = "success") {
  fallbackMessage.value = text;
  fallbackType.value = ["success", "info", "warning", "error"].includes(type) ? type : "success";
  fallbackVisible.value = true;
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

// 3.9.6 P0-7：Dock 上两个跳页签的按钮（手动网盘整理 / 智能体检）。
// 与工作台 Dock 同一个 handler：dashboardRef.navTo；独立页的
// DashboardPage 不以内嵌方式挂载，navTo 只写 sessionStorage 指名首屏页签，
// 跳转靠格子自带的 href（#/plugin-app/CloudSubscribeX/main）——Dock 是
// <button> 没有 href，这里补一步同款 hash 跳转，不是另写一套接线。
// 工作台 Dock 的“智能体检”同样只跳驱动页签、不执行体检（H12 属 P3），
// 本处与工作台保持一致。
function goWorkbenchTab(tab) {
  dashboardRef.value?.navTo?.(tab);
  try {
    window.location.hash = "#/plugin-app/CloudSubscribeX/main";
  } catch (_) {
    // hash 跳转不可用时忽略，页签指名已写入 sessionStorage。
  }
}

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
async function openConfig() {
  if (configLoading.value) return;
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

/* 3.8.3：宿主弹窗模式的根高度——与 AppPage.vue 同一根因：宿主弹窗
   （Vuetify v-dialog）上下各有 24px 边距，内容盒只有 100dvh - 48px；
   此前 100dvh 会高出 48px、多出的部分被弹窗裁掉，窗口底部的 Dock
   正好落在被裁区里（见 AppPage.vue 注释的 3.8.2 真机量测）。 */
.app-page-dashboard-root.is-host-dialog-page {
  height: calc(100dvh - 48px);
  max-height: calc(100dvh - 48px);
}
</style>
