<template>
  <!-- 3.8.0：115STRM 式毛玻璃窗口壳（复刻原型）：顶部 aurora 光晕 →
    顶栏（圆角图标 + 标题 + 已启用/任务运行中徽标 + 副标题；右侧：
    刷新状态 / 配置中心 / 关闭）→ 内容区 → 底部 Dock（#footer，
    仅仪表盘页提供，in-flow 页脚）。
    3.8.1：副标题与按钮按原型规格——副标题“点击任意状态或功能模块
    即可直达对应配置分组”；刷新状态 subtle sm、配置中心 primary sm。 -->
  <CsxWindow
    ref="csxWindowRef"
    title="网盘订阅助手"
    subtitle="点击任意状态或功能模块即可直达对应配置分组"
    :task-running="taskRunning"
    :on-close="isHostDialogPage ? closeHostDialog : null"
    :class="['cloud-app-page', { 'is-host-dialog-page': isHostDialogPage }]">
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

    <!-- 3.8.1：首页底部 Dock（复刻原型，in-flow 页脚，不 fixed/sticky）：
      粉色浅底“手动网盘整理”首位 / 立即搜索 / 全量生成STRM / 智能体检，
      右侧“快捷任务栏”。仅仪表盘页提供，切到七页签时 Dock 收起。
      3.9.5：单行横向滚动、不换行（主题 .csx-window-footer flex-wrap:
      nowrap + 按钮 flex-shrink: 0，按原型 .dock）；此前 390px 下允许
      换行成两行，Howard 3.9.4 手机反馈已确认是 bug，不再保留。 -->
    <template v-if="mainTab === 'dashboard'" #footer>
      <button type="button" class="csx-btn csx-btn--pink" @click="dashboardRef?.navTo?.('organize')">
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
      <button type="button" class="csx-btn csx-btn--subtle" @click="dashboardRef?.navTo?.('drive')">
        <v-icon size="16" icon="mdi-heart-pulse" />
        <span>智能体检</span>
      </button>
      <span class="csx-spacer" />
      <span class="csx-dock-note">快捷任务栏</span>
    </template>

    <!-- 3.7.2：首页只留仪表盘（DashboardPage 嵌入，115STRM 首页版式：
      账户 + 系统状态 → 七模块导航 → 转存统计 → 进行中任务 → 最近转存
      → 频道监控 / 渠道摘要），七页签是分开的视图、由格子 /
      导航进入，不再与仪表盘同屏堆叠。3.7.3：七模块导航格子提到状态
      行之后、统计之前（115STRM 首页 ROW 2 功能 tile 的位置，醒目在前）；
      统计与进行中任务按上游节顺序放在 tile 之后。仪表盘区与七个 .workspace-pane
      互斥显示（v-show 按 mainTab 切换）；3.7.6：页签切换条已删，导航只走
      仪表盘格子（onDashboardNavigate 切 mainTab），每页签顶部有标题行
      （返回仪表盘 + 页签标题 + 本页独有操作）。首屏默认仪表盘；3.4.0 的三页（订阅任务 / 失败
      记录 / 渠道管理）已拆分：
      - 失败记录曾按 stage 分流进搜索 / 订阅 / 下载 / 整理四页；
      - 3.7.5：四页的失败记录表全部删除（表组件与数据层一并删除，后端
        失败记录接口亦删，洗版入口除外），首页“最近转存”同步删除；
      - 订阅页收窄：转存统计与最近转存移出（仪表盘 Dashboard.vue 已有
        同一份 /overview 数据，不再两处并存）；
      - 离线任务由「更多」菜单弹窗移到下载页常驻；
      - 体检由「更多」菜单弹窗移到网盘驱动页卡片，菜单入口取消。
      3.7.3 留白：顶栏 / 七页签 pane 各自在 scoped 样式里写死
      横向 gutter（16px，≤959px 12px），仪表盘的留白由 DashboardPage
      自身样式保证；不靠宿主 Vuetify .v-container（生产构建不带
      vuetify/styles，3.7.2 窄屏截图上它就是 0）。 -->
    <div ref="workspaceBodyRef" class="workspace-body">
      <!-- 仪表盘区：复用 3.7.0 DashboardPage（embedded：隐藏自己的标题
        行与底部快捷操作卡，导航直接切页签）。只在 mainTab 为 dashboard
        时显示；切到七页签时隐藏，不再与页签同屏。数据随工作台首屏加载。 -->
      <div v-show="mainTab === 'dashboard'" class="workspace-dashboard">
        <DashboardPage
          ref="dashboardRef"
          embedded
          :api="api"
          :plugin-id="pluginId"
          :module-switch-counts="moduleSwitchCounts"
          :module-counts-ready="moduleCountsReady"
          :staging-path="tabConfig.organize_staging_path"
          @navigate="onDashboardNavigate"
          @open-cache="cacheVisible = true"
          @immediate-search="openImmediateSearchConfirm"
          @stop-all="confirmStopSync"
          @open-config="openConfig" />
      </div>

      <!-- 3.9.0：非首页模块统一左侧导航栏（对齐配置中心/原型），手机端隐藏。 -->
      <aside v-if="mainTab !== 'dashboard'" class="workspace-sidebar d-none d-md-flex">
        <button type="button" class="ws-nav-item ws-nav-home" @click="mainTab = 'dashboard'">
          <v-icon icon="mdi-view-dashboard-outline" size="18" />
          <span>返回仪表盘</span>
        </button>
        <div class="ws-nav-divider" />
        <button
          v-for="item in WORKSPACE_NAV"
          :key="item.value"
          type="button"
          class="ws-nav-item"
          :class="{ 'ws-nav-item--active': mainTab === item.value }"
          @click="mainTab = item.value">
          <v-icon :icon="item.icon" size="18" />
          <span>{{ item.title }}</span>
        </button>
      </aside>

      <div class="workspace-panes">
      <div v-show="mainTab === 'search'" class="workspace-pane search-pane">
        <!-- 3.9.5：原型单行导航栏（Brand 栏：圆角图标 + 标题 … 本页操作 +
          返回仪表盘 primary sm），替换 3.7.6 的旧顶栏（左侧返回 +
          居中标题）。其余六页签同款。 -->
        <div class="pane-nav-bar">
          <span class="csx-squircle-icon"><v-icon icon="mdi-magnify" size="18" /></span>
          <h2 class="pane-nav-title">网盘搜索</h2>
          <span class="csx-spacer" />
          <v-btn class="pane-nav-action-btn" variant="tonal" color="secondary" prepend-icon="mdi-link-variant-plus" @click="openManualDialog()">手动添加</v-btn>
          <button type="button" class="csx-btn csx-btn--primary csx-btn--sm" title="返回仪表盘" @click="mainTab = 'dashboard'">
            <v-icon size="16" icon="mdi-arrow-left" />
            <span>返回仪表盘</span>
          </button>
        </div>
        <SearchTab
          :api="api"
          :plugin-id="pluginId"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('search')"
          :dirty="tabDirty"
          :saving="tabSaving"
          @save="saveTabConfig"
          @goto-tg-monitor="mainTab = 'channels'" />
      </div>

      <div v-show="mainTab === 'subscribe'" class="workspace-pane subscribe-pane">
        <div class="pane-nav-bar">
          <span class="csx-squircle-icon"><v-icon icon="mdi-format-list-checks" size="18" /></span>
          <h2 class="pane-nav-title">订阅管理</h2>
          <span class="csx-spacer" />
          <button type="button" class="csx-btn csx-btn--primary csx-btn--sm" title="返回仪表盘" @click="mainTab = 'dashboard'">
            <v-icon size="16" icon="mdi-arrow-left" />
            <span>返回仪表盘</span>
          </button>
        </div>
        <SubscribeTab
          :api="api"
          :plugin-id="pluginId"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('subscribe')"
          :search-section="tabSection('search')"
          :download-section="tabSection('download')"
          :dirty="tabDirty"
          :saving="tabSaving"
          @save="saveTabConfig"
          @goto-tg-monitor="mainTab = 'channels'" />
      </div>

      <div v-show="mainTab === 'download'" class="workspace-pane download-pane">
        <div class="pane-nav-bar">
          <span class="csx-squircle-icon"><v-icon icon="mdi-cloud-download-outline" size="18" /></span>
          <h2 class="pane-nav-title">下载管理</h2>
          <span class="csx-spacer" />
          <v-btn class="pane-nav-action-btn" variant="tonal" :color="transferPaused ? 'success' : 'warning'" :prepend-icon="transferPaused ? 'mdi-play-circle-outline' : 'mdi-pause-circle-outline'" :disabled="transferPauseLoading" @click="toggleTransferPause">{{ transferPaused ? "恢复转存" : "暂停转存" }}</v-btn>
          <button type="button" class="csx-btn csx-btn--primary csx-btn--sm" title="返回仪表盘" @click="mainTab = 'dashboard'">
            <v-icon size="16" icon="mdi-arrow-left" />
            <span>返回仪表盘</span>
          </button>
        </div>
        <DownloadTab
          :api="api"
          :plugin-id="pluginId"
          :active="mainTab === 'download'"
          :offline-supported="offlineSupported"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('download')"
          :dirty="tabDirty"
          :saving="tabSaving"
          @save="saveTabConfig" />
      </div>

      <div v-show="mainTab === 'organize'" class="workspace-pane organize-pane">
        <div class="pane-nav-bar">
          <span class="csx-squircle-icon"><v-icon icon="mdi-folder-move-outline" size="18" /></span>
          <h2 class="pane-nav-title">网盘整理</h2>
          <span class="csx-spacer" />
          <button type="button" class="csx-btn csx-btn--primary csx-btn--sm" title="返回仪表盘" @click="mainTab = 'dashboard'">
            <v-icon size="16" icon="mdi-arrow-left" />
            <span>返回仪表盘</span>
          </button>
        </div>
        <!-- 3.8.0：115STRM 式网盘整理工作台（源目录选择器 + 目录对卡片 +
          2 开关 + 间隔定时 + 立即执行）；下方仍是整理配置（已去重，
          见 organizeTabSection：定时整理只留工作台未绑的 2 开关，
          总开关与已绑 3 字段不重复出现）。 -->
        <OrganizeWorkbench
          :api="api"
          :plugin-id="pluginId"
          :config="tabConfig"
          :options="tabOptions" />
        <OrganizeTab
          :api="api"
          :plugin-id="pluginId"
          :config="tabConfig"
          :options="tabOptions"
          :section="organizeTabSection"
          :dirty="tabDirty"
          :saving="tabSaving"
          @save="saveTabConfig" />
      </div>

      <div v-show="mainTab === 'strm'" class="workspace-pane strm-pane">
        <div class="pane-nav-bar">
          <span class="csx-squircle-icon"><v-icon icon="mdi-file-video-outline" size="18" /></span>
          <h2 class="pane-nav-title">STRM生成</h2>
          <span class="csx-spacer" />
          <button type="button" class="csx-btn csx-btn--primary csx-btn--sm" title="返回仪表盘" @click="mainTab = 'dashboard'">
            <v-icon size="16" icon="mdi-arrow-left" />
            <span>返回仪表盘</span>
          </button>
        </div>
        <StrmTab
          :api="api"
          :plugin-id="pluginId"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('strm')"
          :dirty="tabDirty"
          :saving="tabSaving"
          @save="saveTabConfig" />
      </div>

      <div v-show="mainTab === 'drive'" class="workspace-pane drive-pane">
        <div class="pane-nav-bar">
          <span class="csx-squircle-icon"><v-icon icon="mdi-cloud-cog-outline" size="18" /></span>
          <h2 class="pane-nav-title">网盘驱动</h2>
          <span class="csx-spacer" />
          <button type="button" class="csx-btn csx-btn--primary csx-btn--sm" title="返回仪表盘" @click="mainTab = 'dashboard'">
            <v-icon size="16" icon="mdi-arrow-left" />
            <span>返回仪表盘</span>
          </button>
        </div>
        <DriveTab
          :api="api"
          :plugin-id="pluginId"
          :active="mainTab === 'drive'"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('drive')"
          :dirty="tabDirty"
          :saving="tabSaving"
          @save="saveTabConfig" />
      </div>

      <div v-show="mainTab === 'channels'" class="workspace-pane channels-pane">
        <div class="pane-nav-bar">
          <span class="csx-squircle-icon"><v-icon icon="mdi-hub-outline" size="18" /></span>
          <h2 class="pane-nav-title">渠道管理</h2>
          <span class="csx-spacer" />
          <button type="button" class="csx-btn csx-btn--primary csx-btn--sm" title="返回仪表盘" @click="mainTab = 'dashboard'">
            <v-icon size="16" icon="mdi-arrow-left" />
            <span>返回仪表盘</span>
          </button>
        </div>
        <ChannelManager :api="api" :plugin-id="pluginId" :active="mainTab === 'channels'" />
      </div>
      </div>
    </div>

    <ManualResourceDialog
      v-show="manualVisible"
      v-model="manualVisible"
      :api="api"
      :plugin-id="pluginId"
      @started="manualStarted" />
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
      v-if="stopVisible"
      v-model="stopVisible"
      :title="stoppingTask ? '停止任务' : '停止全部任务'"
      icon="mdi-stop-circle-outline"
      icon-color="warning"
      alert-type="warning"
      :alert-text="['downloading', 'transferring', 'postprocessing'].includes(stoppingTask?.status)
        ? '将停止插件文件后处理；离线任务、已下载文件和STRM均会保留。'
        : '任务将在安全节点停止，已完成的处理不会回退。'"
      confirm-text="确认停止"
      confirm-color="warning"
      :loading="stopping"
      persistent
      @confirm="stopConfirmed">
      <div v-if="stoppingTask">确认停止“{{ stoppingTask.title || "此任务" }}”？</div>
      <div v-else-if="stoppableTaskCount > 0">确认停止当前 {{ stoppableTaskCount }} 个等待或运行中的任务？</div>
      <div v-else>确认停止当前订阅任务？</div>
    </ConfirmDialog>
    <DirectoryDialog
      v-show="directoryVisible"
      v-model="directoryVisible"
      :api="api"
      :mode="directoryMode"
      :provider="directoryProvider"
      :initial-path="directoryInitialPath"
      @select="selectDirectory" />
    <v-dialog v-model="configVisible" attach="body" max-width="62rem" :fullscreen="isMobile" class="config-dialog" :content-class="dialogContentClass">
      <Config
        v-if="configVisible"
        :api="api"
        :initial-config="configData"
        :show-switch="false"
        @close="configVisible = false"
        @back-to-overview="backToOverview" />
    </v-dialog>

    <ConfirmDialog
      v-if="cacheVisible"
      v-model="cacheVisible"
      title="清理缓存"
      icon="mdi-cached"
      icon-color="primary"
      :options="CACHE_CATEGORIES"
      :default-selected="['search']"
      show-select-all
      show-selected-count
      confirm-text="确认清理"
      :loading="clearingCache"
      @confirm="clearCache" />

    <v-snackbar v-model="fallbackVisible" :color="fallbackType" :style="snackbarTextStyle" location="top" timeout="3000">
      {{ fallbackMessage }}
    </v-snackbar>
  </CsxWindow>
</template>

<script setup>
import {computed, defineAsyncComponent, nextTick, onMounted, provide, reactive, ref, watch} from "vue";
import {useDisplay} from "vuetify";

import ChannelManager from "./dashboard/ChannelManager.vue";
import CsxWindow from "./CsxWindow.vue";
import DashboardPage from "./dashboard/DashboardPage.vue";
import OrganizeWorkbench from "./organize/OrganizeWorkbench.vue";
import SearchTab from "./tabs/SearchTab.vue";
import SubscribeTab from "./tabs/SubscribeTab.vue";
import DownloadTab from "./tabs/DownloadTab.vue";
import OrganizeTab from "./tabs/OrganizeTab.vue";
import StrmTab from "./tabs/StrmTab.vue";
import DriveTab from "./tabs/DriveTab.vue";
import {useRuntimeData} from "../composables/useRuntimeData.js";
import {CACHE_CATEGORIES, useCacheActions} from "../composables/useCacheActions.js";
import {createTabSections} from "../config/tabFields.js";
import { useCsxHostTheme } from "../composables/useCsxHostTheme.js";
const { dialogContentClass } = useCsxHostTheme();

const Config = defineAsyncComponent(() => import("./Config.vue"))
const ConfirmDialog = defineAsyncComponent(() => import("./dialogs/ConfirmDialog.vue"));
const ManualResourceDialog = defineAsyncComponent(() => import("./dialogs/ManualResourceDialog.vue"))
const DirectoryDialog = defineAsyncComponent(() => import("./dialogs/DirectoryDialog.vue"))

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  navKey: { type: String, default: "main" },
  // MoviePilot 宿主以全屏弹窗打开插件页时传入；独立页面路由不传。
  onClose: { type: Function, default: null },
})

// 宿主弹窗模式：手机端宿主弹窗盖住自己的底部导航，页面需自带返回入口。
const isHostDialogPage = computed(() => typeof props.onClose === "function")

function closeHostDialog() {
  try {
    props.onClose?.()
  } catch (e) {
    console.warn("关闭插件页失败", e)
  }
}

// 全局转存暂停开关（3.7.6：入口从顶栏「更多」菜单搬到下载页标题行）
const transferPaused = ref(false)
const transferPauseLoading = ref(false)

async function loadTransferPause() {
  try {
    const result = await api.get(`plugin/${props.pluginId}/sync/pause`)
    if (result?.success === false) return
    transferPaused.value = Boolean(result?.data?.paused)
  } catch (e) {
    console.warn("读取转存暂停状态失败", e)
  }
}

async function toggleTransferPause() {
  if (transferPauseLoading.value) return
  transferPauseLoading.value = true
  try {
    const result = await api.post(`plugin/${props.pluginId}/sync/pause`, {
      paused: !transferPaused.value,
    })
    if (result?.success === false) throw new Error(result?.message || "切换暂停失败")
    transferPaused.value = Boolean(result?.data?.paused)
    notify(result?.message || (transferPaused.value ? "已暂停转存" : "已恢复转存"))
  } catch (e) {
    notify(e.message || "切换暂停失败", "error")
  } finally {
    transferPauseLoading.value = false
  }
}

const api = props.api
const display = useDisplay()
const isMobile = computed(() => display.xs.value)
const fallbackVisible = ref(false)
const fallbackMessage = ref("")
const fallbackType = ref("success")

const snackbarTextStyle = computed(() => ({
  color: `rgb(var(--v-theme-on-${fallbackType.value || "success"}))`,
}))

// #46 §6：七页签。直达路由进渠道管理时 AppPage 按 navKey 分流到
// ChannelManager，不走本组件；3.7.2：首页只留仪表盘，七页签是分开的
// 视图、由仪表盘格子 / 导航进入。仪表盘 DashboardPage 的七页签快捷
// 入口经 sessionStorage 指名首屏页签；未指名时首屏是仪表盘。
const MAIN_TABS = ["search", "subscribe", "download", "organize", "strm", "drive", "channels"]
const DEFAULT_TAB = "subscribe"
const mainTab = ref(props.navKey === "channels" ? "channels" : "dashboard")
const workspaceBodyRef = ref(null)

// 3.7.2：仪表盘区内导航（七模块 tile / 查看全部 / 打开渠道管理）：
// 直接切页签，不跳路由、不写 sessionStorage；无效目标落到订阅页
// （DEFAULT_TAB），不直接 return。切页签后的滚到顶由 watch(mainTab)
// 统一处理（仪表盘↔页签切换时把 .workspace-body 的 scrollTop 置 0）。
function onDashboardNavigate(value) {
  mainTab.value = MAIN_TABS.includes(value) ? value : DEFAULT_TAB
}

// #46 UI 修复：页签对应的 ui_options scope。切换页签时必须补拉，
// 否则「网盘驱动」的 driver_schemas 永远不加载，115 设置字段渲染为空。
const TAB_OPTION_SCOPES = {search: "search", drive: "drive"}
const WORKSPACE_NAV = [
  {value: "search", title: "搜索", icon: "mdi-magnify"},
  {value: "subscribe", title: "订阅", icon: "mdi-format-list-checks"},
  {value: "download", title: "下载", icon: "mdi-cloud-download-outline"},
  {value: "organize", title: "整理", icon: "mdi-folder-move-outline"},
  {value: "strm", title: "STRM", icon: "mdi-file-video-outline"},
  {value: "drive", title: "网盘驱动", icon: "mdi-cloud-cog-outline"},
  {value: "channels", title: "渠道管理", icon: "mdi-hub-outline"},
]

// ---- 页签级配置（TabConfigSection 的数据层） ----
// 与设置弹窗同一批字段定义（tabFields.js 的 TAB_LAYOUT），只换挂载点：
// 页签改配置直接写 tabConfig，保存走同一 config/save 接口；设置弹窗
// 仍用自己的 initialConfig 副本（openConfig 每次重拉，不冲突）。
// 驱动 / 搜索动态 schema 的加载逻辑（Config.vue:930-946 同款）也搬到
// 这里：页签是驱动/搜索 schema 的新挂载点，设置弹窗保留自己的加载
// 逻辑作兜底。
const tabConfig = reactive({})
const tabConfigSnapshot = ref("{}")
const tabSaving = ref(false)
const tabConfigLoaded = ref(false)
const tabOptions = reactive({
  sections: [],
  defaults: {},
  subscribes: [],
  mediaservers: [],
  mediaLibraryWebhookUrls: {},
  notificationTypes: [],
  cloudDrives: [],
  resourceTypes: [],
  sources: [],
  account: {},
  accounts: {},
  searchAccounts: {},
  pansou: {},
  dynamicOptionLoading: {},
  dynamicOptionErrors: {},
  driverSchemas: [],
  searchSchemas: [],
  checkinSchemas: {providers: [], groups: []},
  rsshubInstances: [],
  rsshubLoading: false,
})
const tabSections = computed(() => createTabSections(tabOptions, tabConfig))
function tabSection(value) {
  return tabSections.value.find((s) => s.value === value) || {value, title: value, groups: []}
}

// 3.9.1：工作台整理页只留一份整理配置——工作台（OrganizeWorkbench）
// 已有源目录选择器 + 整理选项 2 开关 + 定时整理（间隔 + 立即执行），
// 下面的 legacy 整理页签（OrganizeTab）只补它没有的组。
// 3.9.6 P0-8：定时整理组不再整组过滤——工作台已绑启用/间隔，legacy
// 只补未绑定的 2 开关（organize_schedule_auto_execute /
// organize_schedule_notify）；P0-9 总开关 organize_enabled 也在工作台
// 首组已绑，legacy 里同样去掉。tabFields.js 的 organize 来源不动。
const ORGANIZE_WORKBENCH_FIELD_KEYS = Object.freeze([
  "organize_enabled",
  "organize_include_subtitles",
  "organize_staging_path",
  "organize_staging_cleanup",
])
const ORGANIZE_SCHEDULE_WORKBENCH_KEYS = Object.freeze([
  "organize_schedule_enabled",
  "organize_schedule_interval_hours",
])
const organizeTabSection = computed(() => {
  const section = tabSection("organize")
  return {
    ...section,
    groups: (section.groups || [])
      .map((g) => ({
        ...g,
        fields: (g.fields || []).filter((f) => {
          if (ORGANIZE_WORKBENCH_FIELD_KEYS.includes(f?.key)) return false
          if (
            g?.title === "定时整理" &&
            ORGANIZE_SCHEDULE_WORKBENCH_KEYS.includes(f?.key)
          )
            return false
          return true
        }),
      }))
      .filter((g) => (g.fields || []).length > 0),
  }
})

// 3.7.5：功能配置概览「已启用 n / 7」——口径与 Config.vue 的
// sectionSwitchCounts 完全一致（字段 type === "switch" 且当前配置值
// 为真即算一个已开开关），只把统计对象从设置弹窗的 6 个分组换成
// 七模块页签（tabFields.js 的 TAB_LAYOUT 与设置共用同一批字段定义，
// 不复制、不新增口径）。模块算已启用当且仅当它的页签分组里至少有
// 一个开关是开的；n 即 7 个模块里满足该条件的个数。
// 就绪门控（Config.vue sectionCountsReady 同款思路）：配置模型未加载
// 完（loadTabConfig）或页签分组还没展开前不显示数字，避免早期 0/7
// 误导；驱动 / 搜索的动态 schema 开关在对应 scope 加载后才进入统计。
const moduleSwitchCounts = computed(() => {
  const counts = {}
  for (const section of tabSections.value || []) {
    let count = 0
    for (const group of section.groups || []) {
      for (const field of group.fields || []) {
        if (field?.type === "switch" && field?.key && tabConfig[field.key]) count += 1
      }
    }
    counts[section.value] = count
  }
  return counts
})
const moduleCountsReady = computed(
  () =>
    tabConfigLoaded.value &&
    (tabSections.value || []).length > 0 &&
    (tabSections.value || []).every((section) => (section.groups || []).length > 0),
)

const tabDirty = computed(() => {
  if (!tabConfigLoaded.value) return false
  return JSON.stringify(tabConfig) !== tabConfigSnapshot.value
})

function unwrapResponse(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) {
    return raw.data
  }
  return raw || {}
}

function applyTabOptions(data) {
  Object.entries(data.defaults || {}).forEach(([key, value]) => {
    if (!(key in tabConfig)) tabConfig[key] = value
  })
  if (data.defaults && typeof data.defaults === "object") {
    tabOptions.defaults = data.defaults
  }
  if ("sections" in data && Array.isArray(data.sections)) {
    tabOptions.sections = data.sections;
  }
  if ("subscribes" in data) {
    tabOptions.subscribes = Array.isArray(data.subscribes) ? data.subscribes : []
  }
  if ("mediaservers" in data) {
    tabOptions.mediaservers = Array.isArray(data.mediaservers) ? data.mediaservers : []
  }
  if ("media_library_webhook_urls" in data) {
    tabOptions.mediaLibraryWebhookUrls =
      data.media_library_webhook_urls && typeof data.media_library_webhook_urls === "object"
        ? data.media_library_webhook_urls
        : {}
  }
  if ("notification_types" in data) {
    tabOptions.notificationTypes = Array.isArray(data.notification_types) ? data.notification_types : []
  }
  if ("cloud_drives" in data) {
    tabOptions.cloudDrives = Array.isArray(data.cloud_drives) ? data.cloud_drives : []
  }
  if ("resource_types" in data) {
    tabOptions.resourceTypes = Array.isArray(data.resource_types) ? data.resource_types : [];
  }
  if ("sources" in data) {
    tabOptions.sources = Array.isArray(data.sources) ? data.sources : [];
  }
  if ("account" in data) {
    tabOptions.account = data.account && typeof data.account === "object" ? data.account : {}
  }
  if ("accounts" in data) {
    tabOptions.accounts = data.accounts && typeof data.accounts === "object" ? data.accounts : {}
  }
  if ("search_accounts" in data) {
    tabOptions.searchAccounts =
      data.search_accounts && typeof data.search_accounts === "object" ? data.search_accounts : {}
  }
  if ("pansou" in data) {
    tabOptions.pansou = data.pansou && typeof data.pansou === "object" ? data.pansou : {}
  }
  if ("driver_schemas" in data) {
    tabOptions.driverSchemas = Array.isArray(data.driver_schemas) ? data.driver_schemas : [];
    tabOptions.driverSchemas.forEach((schema) => {
      (schema.groups || []).forEach((group) => {
        (group.fields || []).forEach((field) => {
          if (field.key && field.default !== undefined && field.default !== null) {
            if (!(field.key in tabConfig) || tabConfig[field.key] === "" || tabConfig[field.key] === null || tabConfig[field.key] === undefined) {
              tabConfig[field.key] = field.default;
            }
          }
        });
      });
    });
  }
  if ("search_schemas" in data) {
    tabOptions.searchSchemas = Array.isArray(data.search_schemas) ? data.search_schemas : [];
    tabOptions.searchSchemas.forEach((schema) => {
      (schema.groups || []).forEach((group) => {
        (group.fields || []).forEach((field) => {
          if (field.key && field.default !== undefined && field.default !== null) {
            if (!(field.key in tabConfig) || tabConfig[field.key] === "" || tabConfig[field.key] === null || tabConfig[field.key] === undefined) {
              tabConfig[field.key] = field.default;
            }
          }
        });
      });
    });
  }
  if ("checkin_schemas" in data) {
    tabOptions.checkinSchemas =
      data.checkin_schemas && typeof data.checkin_schemas === "object"
        ? data.checkin_schemas
        : {providers: [], groups: []};
    (tabOptions.checkinSchemas.groups || []).forEach((group) => {
      (group.fields || []).forEach((field) => {
        if (field.key && field.default !== undefined && field.default !== null) {
          if (!(field.key in tabConfig) || tabConfig[field.key] === "" || tabConfig[field.key] === null || tabConfig[field.key] === undefined) {
            tabConfig[field.key] = field.default;
          }
        }
      });
    });
  }
}

const loadedTabOptionScopes = new Set()
const tabOptionScopeRequests = new Map()

async function loadTabOptions(scope = "base", {force = false, refresh = false} = {}) {
  const normalizedScope = String(scope || "base").trim().toLowerCase()
  if (!force && loadedTabOptionScopes.has(normalizedScope)) return
  if (tabOptionScopeRequests.has(normalizedScope)) {
    return tabOptionScopeRequests.get(normalizedScope)
  }
  const request = (async () => {
    if (normalizedScope === "base") tabOptions.rsshubLoading = true;
    const query = new URLSearchParams({ scope: normalizedScope })
    if (refresh) query.set("refresh", "true");
    const response = unwrapResponse(await api.get(`plugin/CloudSubscribeX/ui_options?${query}`))
    if (response.success === false) {
      throw new Error(response.message || "加载配置选项失败")
    }
    applyTabOptions(response.data?.data || response.data || response)
    loadedTabOptionScopes.add(normalizedScope)
    if (normalizedScope === "base") tabOptions.rsshubLoading = false;
  })()
  tabOptionScopeRequests.set(normalizedScope, request)
  try {
    return await request
  } finally {
    if (normalizedScope === "base") tabOptions.rsshubLoading = false;
    tabOptionScopeRequests.delete(normalizedScope)
  }
}

async function loadTabDynamicOptions(descriptor, {refresh = false} = {}) {
  const scope = String(descriptor?.scope || "").trim().toLowerCase();
  if (!scope) return;
  tabOptions.dynamicOptionLoading[scope] = true;
  tabOptions.dynamicOptionErrors[scope] = "";
  try {
    await loadTabOptions(scope, {force: refresh, refresh});
  } catch (error) {
    const message = error?.response?.data?.message || error.message || String(error);
    tabOptions.dynamicOptionErrors[scope] = `加载失败：${message}`;
  } finally {
    tabOptions.dynamicOptionLoading[scope] = false;
  }
}

function refreshTabDynamicOptions(descriptor) {
  return loadTabDynamicOptions(descriptor, {refresh: true});
}

async function loadTabConfig() {
  try {
    const response = await api.get(`plugin/form/${props.pluginId}`)
    const data = response?.data?.model ? response.data : response
    if (!data?.model || typeof data.model !== "object") {
      throw new Error("未能读取当前插件配置")
    }
    Object.assign(tabConfig, JSON.parse(JSON.stringify(data.model)))
    tabConfigSnapshot.value = JSON.stringify(tabConfig)
    tabConfigLoaded.value = true
  } catch (error) {
    notify(error.message || "加载配置失败", "error")
  }
}

async function saveTabConfig() {
  if (tabSaving.value) return false
  tabSaving.value = true
  try {
    const payload = JSON.parse(JSON.stringify(tabConfig))
    delete payload.hdhive_oauth_callback
    const response = unwrapResponse(await api.post("plugin/CloudSubscribeX/config/save", payload))
    if (response.success === false) {
      throw new Error(response.message || "保存配置失败")
    }
    const savedConfig = response.data?.data || response.data
    if (savedConfig && typeof savedConfig === "object") {
      Object.assign(tabConfig, JSON.parse(JSON.stringify(savedConfig)))
    }
    tabConfigSnapshot.value = JSON.stringify(tabConfig)
    notify(response.message || "配置已保存")
    return true
  } catch (e) {
    notify(`保存配置失败：${e.message || e}`, "error")
    return false
  } finally {
    tabSaving.value = false
  }
}

// 页签内 ConfigSection 的特殊操作（TabConfigSection 经 tabConfigHandlers 注入取用）。
const refreshingAccounts = ref([])
const testingProxy = ref(false)
const testingAutoSubscribeProxy = ref(false)
const directoryVisible = ref(false)
const directoryField = ref("")
const directoryMode = ref("cloud")
const directoryProvider = ref("")
const directoryInitialPath = ref("/")

function openDirectoryPicker(fieldKey, provider, isLocal = false, defaultPath = "/") {
  directoryField.value = fieldKey
  directoryMode.value = isLocal ? "local" : "cloud";
  directoryProvider.value = String(provider || tabConfig.cloud_drive || "115")
  directoryInitialPath.value = String(tabConfig[fieldKey] || defaultPath || "/").trim() || "/"
  directoryVisible.value = true
}

function selectDirectory(path) {
  if (directoryField.value) tabConfig[directoryField.value] = path || "/"
}

async function testSearchProxy() {
  if (testingProxy.value) return
  const proxy = String(tabConfig.search_proxy || "").trim()
  if (!proxy) {
    notify("请先填写搜索渠道代理地址", "warning")
    return
  }
  testingProxy.value = true
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/search/proxy/test", {
        proxy,
        username: String(tabConfig.search_proxy_username || "").trim(),
        password: String(tabConfig.search_proxy_password || ""),
      }),
    )
    if (response.success === false) {
      throw new Error(response.message || "代理测试失败")
    }
    const data = response.data?.data || response.data || {}
    const details = [
      Number.isFinite(Number(data.latency_ms)) ? `${Number(data.latency_ms)} ms` : "",
      data.ip ? `IP ${data.ip}` : "",
      data.loc ? `地区 ${data.loc}` : "",
      data.colo ? `节点 ${data.colo}` : "",
    ].filter(Boolean)
    notify(`代理连接成功${details.length ? `：${details.join(" · ")}` : ""}`)
  } catch (error) {
    notify(error?.response?.data?.message || error.message || String(error), "error")
  } finally {
    testingProxy.value = false
  }
}

async function testAutoSubscribeProxy() {
  if (testingAutoSubscribeProxy.value) return;
  const proxy = String(tabConfig.auto_subscribe_proxy || "").trim();
  if (!proxy) {
    notify("请先填写榜单代理地址", "warning");
    return;
  }
  testingAutoSubscribeProxy.value = true;
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/auto_subscribe/proxy/test", {
        proxy,
        username: String(tabConfig.auto_subscribe_proxy_username || "").trim(),
        password: String(tabConfig.auto_subscribe_proxy_password || ""),
      }),
    )
    if (response.success === false) throw new Error(response.message || "代理测试失败");
    notify(response.message || "榜单代理连接成功");
  } catch (error) {
    notify(error?.response?.data?.message || error.message || String(error), "error");
  } finally {
    testingAutoSubscribeProxy.value = false;
  }
}

async function refreshAccount(accountKey, { silent = false } = {}) {
  const normalizedKey = String(accountKey || "").trim().toLowerCase()
  if (!normalizedKey || refreshingAccounts.value.includes(normalizedKey)) return
  refreshingAccounts.value = [...refreshingAccounts.value, normalizedKey]
  try {
    const data = await api.post(`plugin/${props.pluginId}/account/refresh`, {
      key: normalizedKey,
    })
    const payload = data?.data ?? data ?? {}
    const [category, source] = String(payload?.key || normalizedKey).split(":", 2)
    const account = payload?.account && typeof payload.account === "object" ? payload.account : {}
    if (category === "search") {
      tabOptions.searchAccounts = {
        ...tabOptions.searchAccounts,
        [source]: account,
      }
    } else if (category === "drive") {
      tabOptions.accounts = { ...tabOptions.accounts, [source]: account }
      if (String(tabConfig.cloud_drive || "") === source) {
        tabOptions.account = account
      }
    }
    if (!silent) {
      notify(
        payload?.limited ? "刷新过于频繁，已显示最近一次账户信息" : "账户信息已刷新",
        payload?.limited ? "warning" : "success",
      )
    }
  } catch (error) {
    if (!silent) notify(`账户信息刷新失败：${error.message || error}`, "error")
  } finally {
    refreshingAccounts.value = refreshingAccounts.value.filter((key) => key !== normalizedKey)
  }
}

async function copyText(value, label = "Webhook URL") {
  const text = String(value || "")
  if (!text) return
  try {
    let copied = false
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(text)
        copied = true
      } catch (_) {
        // 局域网 HTTP 页面可能暴露 API 但拒绝调用，继续使用兼容方式。
      }
    }
    if (!copied) {
      const input = document.createElement("textarea")
      input.value = text
      input.setAttribute("readonly", "")
      input.style.position = "fixed"
      input.style.opacity = "0"
      document.body.appendChild(input)
      input.select()
      const copied = document.execCommand("copy")
      document.body.removeChild(input)
      if (!copied) throw new Error("浏览器拒绝访问剪贴板")
    }
    notify(`${label}已复制`)
  } catch (error) {
    notify(`复制失败：${error.message || error}`, "error")
  }
}

// 扫码登录 / 搜索源测试 / 榜单测试 / HDHive 授权这四类操作仍在设置弹窗
// 里完成（弹窗壳与对话框都在 Config.vue 内），页签内只给提示，不静默失效。
const SETTINGS_NOTICE_LABELS = {
  scan: "扫码登录",
  "test-source": "搜索源测试",
  "test-auto-subscribe": "榜单测试",
  "hdhive-oauth": "HDHive 授权",
}
function settingsNotice(action) {
  const label = SETTINGS_NOTICE_LABELS[action] || "该操作"
  notify(`${label}请在设置页完成`, "info")
}

provide("tabConfigHandlers", reactive({
  refreshingAccounts,
  testingProxy,
  testingAutoSubscribeProxy,
  notify,
  settingsNotice,
  browseDirectory: openDirectoryPicker,
  testProxy: testSearchProxy,
  testAutoSubscribeProxy,
  refreshAccount,
  copyText,
  loadOptions: loadTabDynamicOptions,
  refreshOptions: refreshTabDynamicOptions,
}))

const manualVisible = ref(false)
const stopVisible = ref(false)
const stoppingTask = ref(null)
const stopping = ref(false)
const configVisible = ref(false)
const configLoading = ref(false)
const configData = ref({})
const cacheVisible = ref(false)
const clearingCache = ref(false)
const searchConfirmVisible = ref(false)
const searchStarting = ref(false)

function notify(text, type = "success") {
  const method = ["success", "info", "warning", "error"].includes(type) ? type : "success"
  fallbackMessage.value = text
  fallbackType.value = method
  fallbackVisible.value = true
}

const { clearCache: clearCacheRequest } = useCacheActions(api, props.pluginId)

const {
  offlineSupported,
  runtime,
  startSync,
  stopSync: stopSyncRequest,
  stopTask: stopTaskRequest,
} = useRuntimeData(api, notify, props.pluginId)

onMounted(() => {
  void loadTransferPause()
  void loadTabConfig()
  void Promise.all([loadTabOptions("base"), loadTabOptions("search")])
  // 仪表盘七页签快捷入口经 sessionStorage 指名首屏页签（见 DashboardPage）；
  // 未指名时首屏是仪表盘（mainTab 初始值），不是订阅页。
  try {
    const saved = window.sessionStorage?.getItem("csxMainTab")
    if (saved && MAIN_TABS.includes(saved) && props.navKey !== "channels") {
      mainTab.value = saved
    }
    window.sessionStorage?.removeItem("csxMainTab")
  } catch (_) {
    // sessionStorage 不可用时忽略，默认仪表盘。
  }
  const initialScope = TAB_OPTION_SCOPES[mainTab.value]
  if (initialScope) void loadTabOptions(initialScope).catch(() => {})
})

watch(mainTab, (tab, prev) => {
  const scope = TAB_OPTION_SCOPES[tab]
  if (scope) void loadTabOptions(scope).catch(() => {})
  // 3.7.2：仪表盘↔页签切换时，nextTick 后把滚动区 scrollTop 置 0
  // （仪表盘很长，不置 0 会落到页签内容中间）；页签之间切换不置 0，
  // 保持现有行为。3.8.0：实际滚动区是 CsxWindow 的 .csx-window-body，
  // .workspace-body 只按内容撑开——两处都置 0（内层是兼容旧测试的
  // 保留接线，实际生效的是窗口 body）。
  if (tab === "dashboard" || prev === "dashboard") {
    nextTick(() => {
      if (workspaceBodyRef.value) workspaceBodyRef.value.scrollTop = 0
      csxWindowRef.value?.scrollBodyToTop?.()
    })
  }
})
const stoppableTaskCount = computed(
  () => (runtime.tasks || []).filter((task) => ["queued", "running"].includes(task.status)).length,
)

// 3.8.0：顶栏“任务运行中”徽标口径 = 有等待或运行中的任务。
const taskRunning = computed(() => stoppableTaskCount.value > 0)

// 3.8.0：顶栏“刷新状态”调仪表盘的 refreshAll（DashboardPage 已 expose）。
const dashboardRef = ref(null)
// 3.8.0：CsxWindow 窗口壳 ref（页签切换时经它把窗口滚动区滚回顶部）。
const csxWindowRef = ref(null)
const dashboardRefreshing = computed(() => Boolean(dashboardRef.value?.refreshing))
function refreshDashboard() {
  dashboardRef.value?.refreshAll?.()
}

// 3.7.6：立即搜索入口只剩首页底部快捷行（DashboardPage @immediate-search
// 发给工作台确认框）；确认框本身仍在工作台，顶栏同步按钮已删。

function openImmediateSearchConfirm() {
  searchConfirmVisible.value = true
}

async function confirmImmediateSearch() {
  if (searchStarting.value) return
  searchStarting.value = true
  try {
    const success = await startSync()
    if (success) searchConfirmVisible.value = false
  } finally {
    searchStarting.value = false
  }
}

async function manualStarted(text) {
  notify(text)
}

function openManualDialog() {
  manualVisible.value = true
}

function confirmStopSync() {
  stoppingTask.value = null
  stopVisible.value = true
}

async function stopConfirmed() {
  if (stopping.value) return
  stopping.value = true
  try {
    const success = stoppingTask.value ? await stopTaskRequest(stoppingTask.value.id) : await stopSyncRequest()
    if (success) {
      stopVisible.value = false
      stoppingTask.value = null
    }
  } finally {
    stopping.value = false
  }
}

async function openConfig() {
  if (configLoading.value) return
  configLoading.value = true
  try {
    const response = await api.get(`plugin/form/${props.pluginId}`)
    const data = response?.data?.model ? response.data : response
    if (!data?.model || typeof data.model !== "object") {
      throw new Error("未能读取当前插件配置")
    }
    configData.value = JSON.parse(JSON.stringify(data.model))
    configVisible.value = true
  } catch (error) {
    notify(error.message || "加载配置失败", "error")
  } finally {
    configLoading.value = false
  }
}

// 3.8.1：设置页“返回总览”——关设置弹窗并切回仪表盘（与单纯“关闭”
// 只关弹窗不同，后者留在当前页签）。
function backToOverview() {
  configVisible.value = false
  mainTab.value = "dashboard"
}

async function clearCache(categories) {
  clearingCache.value = true
  try {
    const message = await clearCacheRequest(categories)
    cacheVisible.value = false
    notify(message)
  } catch (e) {
    notify(e.message || "清理缓存失败", "error")
  } finally {
    clearingCache.value = false
  }
}


</script>

<style scoped>
/* #46 §6：上游结构样式——plain Vuetify，不自研类名。滚动骨架：3.8.0 起
   全站唯一实际滚动区是 CsxWindow 的 .csx-window-body（顶栏固定在它之外
   的外层 flex 列里，不跟内容走）；.workspace-body 在它里面按内容撑开，
   不内滚；不锁 html/body 滚动，表格与卡片内部不另设滚动区。
   3.8.1：.cloud-app-page 不再叠加 gap/padding-top——它直接落在
   .csx-window 根元素上，16px 顶衬 + 12px 三段间距会把窗壳顶出内边距，
   窗口自己的 flex 列（header/body/footer）已够用。 */
.cloud-app-page {
  display: flex;
  box-sizing: border-box;
  min-width: 0;
  height: 100%;
  max-height: 100%;
  min-height: 0;
  flex-direction: column;
  color: rgb(var(--v-theme-on-background));
}

.cloud-app-page.is-host-dialog-page {
  height: 100%;
  max-height: 100%;
}

.close-action {
  flex: 0 0 auto;
}

.app-header,
.app-identity {
  display: flex;
  align-items: center;
}

.app-header {
  flex: 0 0 auto;
  justify-content: space-between;
  gap: 16px;
  min-width: 0;
  /* 3.7.3：顶栏左右留白——外层 AppPage 的 padding: 0 与本组件此前无
     padding，让顶栏在窄屏下贴边；gutter 与内容区一致（16px，≤959px 12px），
     不靠宿主 Vuetify .v-container（生产构建不带 vuetify/styles）。 */
  padding-inline: 16px;
}

.app-identity {
  min-width: 0;
  gap: 10px;
  flex: 1 1 auto;
}

.identity-text {
  min-width: 0;
  flex: 1 1 auto;
}

.identity-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

/* 3.7.5：顶栏已启用徽标——success tonal chip + 6px 绿圆点（115STRM
   首页截图同款）；版本 chip 与副文已删，对应旧样式一并清掉。 */
.enabled-chip {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 600;
}

.enabled-dot {
  width: 6px;
  height: 6px;
  margin-right: 6px;
  border-radius: 50%;
  background: rgb(var(--v-theme-success));
  flex-shrink: 0;
}

.app-identity h1 {
  margin: 0;
  font-size: 1rem;
  font-weight: 650;
  line-height: 1.3;
  letter-spacing: 0;
}

.workspace-body {
  flex: 1 1 auto;
  min-height: 0;
  /* 3.8.1：不内滚——唯一滚动区是 CsxWindow 的 .csx-window-body，
     这里只按内容撑开（此前 overflow-y:auto 造成嵌套双滚动区）。 */
  overflow: visible;
}

/* 3.7.1 根因修复：工作台内嵌的 ConfigSection 不得用内部滚动。
   设置弹窗的挂载链是定高（min(800px, 100dvh - 56px)），height: 100%
   能落到实处、内部滚动正常；工作台挂载链（.workspace-body →
   .workspace-pane → .tab-pane → .tab-config-section）全是高度 auto，
   .config-tab-content 的 height: 100% 落空、.config-section-scroll
   的 flex: 1 1 0 + overflow auto 把自动最小尺寸压成 0，配置区视口
   0 高——DOM 在也看不见、内层滚动滚不出内容（3.6.5 在 ≤959px 修过
   同一塌陷，桌面端当时没修；3.7.0 的 filter 与 ConfigSection 改动
   均未动配置区规则，构建后 dist 逐条比对 3.6.6 相同）。工作台内
   一律自然撑开，由唯一滚动区 .workspace-body 统一滚动；设置弹窗
   与渠道编辑弹窗不在 .workspace-pane 内，不受影响。 */
.workspace-pane :deep(.config-tab-content) {
  height: auto;
  overflow: visible;
}

.workspace-pane :deep(.config-section-scroll) {
  flex: 0 0 auto;
  height: auto;
  overflow: visible;
}

.workspace-pane {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
  /* 3.8.1：横向留白由 .csx-window-body 的 16px 给，这里只补纵向
     （顶 10px + 窗体 6px = 16px，与仪表盘同档；底 8px + 窗体 16px
     = 24px）。此前 16px 横向 padding 会与窗体 padding 叠成 32px。 */
  padding: 10px 0 8px;
}

.workspace-pane :deep(.tab-pane) {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

/* 3.9.5：每页签视图顶部的原型单行导航栏（Brand 栏：圆角图标 + 标题 …
   本页独有操作 + 返回仪表盘 primary sm）——替换 3.7.6 的旧顶栏
   （左侧返回 + 居中标题 grid）。单行不换行：标题 min-width: 0 +
   省略，按钮 flex-shrink: 0，390px 窄屏下标题先缩、按钮不挤；
   与设置弹窗 .config-main-header / 移动端 .sidebar-brand 同一
   形态（标题左、返回右），3.8.8/3.8.9 已改过的页不动。 */
.pane-nav-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: nowrap;
}

.pane-nav-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 650;
  line-height: 1.3;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pane-nav-bar > .csx-btn {
  flex-shrink: 0;
}

.pane-nav-action-btn {
  min-height: 36px;
  padding-inline: 10px;
  font-size: 0.85rem;
  flex-shrink: 0;
  white-space: nowrap;
}

.dialog-card {
  box-shadow: 0 16px 40px rgba(0, 0, 0, 0.16);
}

@media (max-width: 959px) {
  /* 3.8.1：.cloud-app-page 不再叠加 gap/padding-top（见主样式注释）；
     顶栏留白由 .csx-window-header 的 padding 给，不再这里补。 */
  .app-header {
    align-items: flex-start;
    padding-inline: 12px;
  }
}

@media (max-width: 600px) {
  .app-header {
    align-items: center;
    gap: 8px;
  }

  .app-identity {
    flex: 1 1 auto;
    gap: 6px;
    overflow: hidden;
    min-width: 0;
  }

  .app-identity h1 {
    font-size: 0.95rem;
  }

  .app-identity p {
    display: none;
  }
}

/* 3.7.6：页签切换条已删（3.7.2 的移动端页签箭头 / 44px 触控规则随之
   清掉）；保存条 safe-area 与窄屏 gutter 保留。 */
@media (max-width: 959px) {
  .workspace-pane {
    /* 3.8.1：横向留白由窗体给，这里只补纵向；底部 72px 预留随
       in-flow Dock 不再需要（Dock 在窗体页脚，不会盖住内容）。 */
    padding: 8px 0 4px;
  }
  .app-header {
    gap: 8px;
  }
  .app-identity p {
    display: none;
  }
}
</style>

<style scoped>
/* 3.9.0：非首页模块左侧导航栏（对齐配置中心/原型）。 */
.workspace-sidebar { display: none; }
@media (min-width: 960px) {
  .workspace-body {
    display: flex;
    gap: 16px;
    align-items: flex-start;
  }
  .workspace-panes { flex: 1 1 auto; min-width: 0; }
  .workspace-sidebar {
    display: flex !important;
    flex: 0 0 176px;
    flex-direction: column;
    gap: 2px;
    padding: 8px;
    border: 1px solid rgba(var(--v-border-color), 0.12);
    border-radius: 12px;
    background: rgb(var(--v-theme-surface));
    position: sticky;
    top: 0;
    z-index: 1;
  }
}
.ws-nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 38px;
  padding: 0 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.7);
  cursor: pointer;
  text-align: left;
  font-size: 13px;
}
.ws-nav-item:hover { background: rgba(var(--v-theme-on-surface), 0.05); }
.ws-nav-item--active {
  background: rgba(var(--v-theme-primary), 0.1);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}
.ws-nav-divider {
  height: 1px;
  margin: 6px 4px;
  background: rgba(var(--v-border-color), 0.12);
}
</style>
