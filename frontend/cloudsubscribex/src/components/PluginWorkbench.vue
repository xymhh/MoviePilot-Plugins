<template>
  <div :class="['cloud-app-page', { 'is-host-dialog-page': isHostDialogPage }]">
    <header class="app-header">
      <v-btn
        v-if="isHostDialogPage"
        class="close-action"
        variant="tonal"
        color="primary"
        icon="mdi-arrow-left"
        title="返回"
        aria-label="返回"
        @click="closeHostDialog" />
      <div class="app-identity">
        <v-avatar color="primary" variant="tonal" size="42">
          <v-icon icon="mdi-cloud-sync-outline" size="23" />
        </v-avatar>
        <div class="identity-text">
          <div class="identity-title-row">
            <h1 class="text-truncate">网盘订阅助手</h1>
            <!-- 3.7.5：顶栏按 115STRM 首页截图重排——标题 + 已启用徽标。
              页面在 MP 里能打开即插件已启用（与 DashboardPage 传给
              SystemStatusCard 的 :plugin-enabled="true" 同一口径）；
              3.7.4 真机验证确认的残留全部删掉：副文、版本 chip、
              “同步中/就绪”状态 chip。 -->
            <v-chip size="small" color="success" variant="tonal" class="enabled-chip">
              <span class="enabled-dot" />已启用
            </v-chip>
          </div>
        </div>
      </div>
      <div class="app-actions">
        <v-btn
          class="manual-action"
          variant="tonal"
          color="secondary"
          prepend-icon="mdi-link-variant-plus"
          title="手动添加"
          @click="openManualDialog()">
          <span class="action-label">手动添加</span>
        </v-btn>
        <v-btn
          :class="['sync-action', { 'sync-action-active': active }]"
          :color="active ? 'warning' : 'primary'"
          variant="flat"
          :prepend-icon="active ? 'mdi-stop-circle-outline' : 'mdi-magnify'"
          :disabled="runtime.status === 'stopping'"
          :loading="runtime.status === 'starting' || searchStarting"
          :title="active ? '停止全部任务' : immediateSearchTitle"
          @click="active ? confirmStopSync() : openImmediateSearchConfirm()">
          <span class="action-label">{{ active ? "停止全部" : immediateSearchLabel }}</span>
        </v-btn>
        <!-- 3.7.5：顶栏按 115STRM 首页截图补齐——刷新状态按钮（仪表盘页
          刷新仪表盘数据，其余页签走 loadPage 刷新当前页）+ 配置中心
          按钮（点开设置，原“设置”改名）。手动添加 / 立即搜索·停止全部 /
          更多菜单是全页签共用的工作台入口，保留不动（见汇报偏差）。 -->
        <v-btn
          class="refresh-action"
          variant="tonal"
          prepend-icon="mdi-refresh"
          :loading="dashboardRef?.refreshing || false"
          title="刷新状态"
          @click="refreshTopBar">
          <span class="action-label">刷新状态</span>
        </v-btn>
        <v-btn
          class="settings-action"
          prepend-icon="mdi-cog-outline"
          variant="tonal"
          color="primary"
          :loading="configLoading"
          title="配置中心"
          @click="openConfig">
          <span class="action-label">配置中心</span>
        </v-btn>
        <v-menu location="bottom end" @update:model-value="handleMoreMenu">
          <template #activator="{ props: menuProps }">
            <v-btn
              v-bind="menuProps"
              class="more-action"
              variant="tonal"
              color="default"
              icon="mdi-dots-vertical"
              title="更多工具" />
          </template>
          <v-list density="compact" class="more-action-list">
            <v-list-item
              :prepend-icon="transferPaused ? 'mdi-play-circle-outline' : 'mdi-pause-circle-outline'"
              :title="transferPaused ? '恢复转存' : '暂停转存'"
              :subtitle="transferPaused ? '已暂停：不再认领新任务' : '正在写文件不打断'"
              :disabled="transferPauseLoading"
              @click="toggleTransferPause" />
            <v-divider class="my-1" />
            <v-list-item
              class="d-md-none"
              prepend-icon="mdi-link-variant-plus"
              title="手动添加"
              @click="openManualDialog()" />
            <v-list-item
              class="d-md-none"
              prepend-icon="mdi-cog-outline"
              title="配置中心"
              @click="openConfig" />
            <v-list-item
              prepend-icon="mdi-cached"
              title="清理缓存"
              @click="cacheVisible = true" />
          </v-list>
        </v-menu>
      </div>
    </header>

    <!-- 3.7.2：首页只留仪表盘（DashboardPage 嵌入，115STRM 首页版式：
      账户 + 系统状态 → 七模块导航 → 转存统计 → 进行中任务 → 最近转存
      → 频道监控 / 渠道摘要），七页签是分开的视图、由格子 /
      导航进入，不再与仪表盘同屏堆叠。3.7.3：七模块导航格子提到状态
      行之后、统计之前（115STRM 首页 ROW 2 功能 tile 的位置，醒目在前）；
      统计与进行中任务按上游节顺序放在 tile 之后。仪表盘区与七个 .workspace-pane
      互斥显示（v-show 按 mainTab 切换）；页签栏 .workspace-tabs-wrap
      仍在唯一滚动区 .workspace-body 内、sticky 吸顶（它是导航，
      不是内容堆叠）。首屏默认仪表盘；3.4.0 的三页（订阅任务 / 失败
      记录 / 渠道管理）已拆分：
      - 失败记录不再单独成页，按 stage 分流进搜索 / 订阅 / 下载 / 整理
        四页（TabFailureTable，见 utils/historyStage.js）；
      - 订阅页收窄：转存统计与最近转存移出（仪表盘 Dashboard.vue 已有
        同一份 /overview 数据，不再两处并存）；
      - 离线任务由「更多」菜单弹窗移到下载页常驻；
      - 体检由「更多」菜单弹窗移到网盘驱动页卡片，菜单入口取消。
      3.7.3 留白：顶栏 / 页签栏 / 七页签 pane 各自在 scoped 样式里写死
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
          @navigate="onDashboardNavigate"
          @open-cache="cacheVisible = true"
          @immediate-search="openImmediateSearchConfirm" />
      </div>

      <div class="workspace-tabs-wrap">
      <v-tabs v-model="mainTab" color="primary" show-arrows>
        <v-tab value="dashboard">
          <v-icon icon="mdi-view-dashboard" size="small" class="mr-2" />
          仪表盘
        </v-tab>
        <v-tab value="search">
          <v-icon icon="mdi-magnify" size="small" class="mr-2" />
          搜索
          <v-chip v-if="tabFailureCount.search" size="x-small" class="ml-2">
            {{ tabFailureCount.search }}
          </v-chip>
        </v-tab>
        <v-tab value="subscribe">
          <v-icon icon="mdi-format-list-checks" size="small" class="mr-2" />
          订阅
          <v-chip v-if="activeTaskCount" size="x-small" class="ml-2">
            {{ activeTaskCount }}
          </v-chip>
        </v-tab>
        <v-tab value="download">
          <v-icon icon="mdi-cloud-download-outline" size="small" class="mr-2" />
          下载
          <v-chip v-if="tabFailureCount.download" size="x-small" class="ml-2">
            {{ tabFailureCount.download }}
          </v-chip>
        </v-tab>
        <v-tab value="organize">
          <v-icon icon="mdi-folder-move-outline" size="small" class="mr-2" />
          整理
          <v-chip v-if="tabFailureCount.organize" size="x-small" class="ml-2">
            {{ tabFailureCount.organize }}
          </v-chip>
        </v-tab>
        <v-tab value="strm">
          <v-icon icon="mdi-file-video-outline" size="small" class="mr-2" />
          STRM
        </v-tab>
        <v-tab value="drive">
          <v-icon icon="mdi-cloud-cog-outline" size="small" class="mr-2" />
          网盘驱动
        </v-tab>
        <v-tab value="channels">
          <v-icon icon="mdi-hub-outline" size="small" class="mr-2" />
          渠道管理
        </v-tab>
      </v-tabs>
      </div>

      <div v-show="mainTab === 'search'" class="workspace-pane search-pane">
        <SearchTab
          :api="api"
          :plugin-id="pluginId"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('search')"
          :dirty="tabDirty"
          :saving="tabSaving"
          :failures="failuresByTab.search"
          :loading="loading"
          :retrying-key="retryingHistoryKey"
          :deleting-key="deletingHistoryKey"
          :status-filter="historyStatus"
          @save="saveTabConfig"
          @manual-add="openManualDialog"
          @immediate-search="openImmediateSearchConfirm"
          @refresh="loadPage"
          @query-change="onHistoryQueryChange"
          @clear="openClearHistory"
          @retry="confirmRetryHistory"
          @retry-failed="confirmRetryFailedHistory"
          @retry-selected="confirmRetrySelectedHistory"
          @mark-success="confirmMarkHistorySuccess"
          @delete="confirmDeleteHistory"
          @delete-records="confirmDeleteRecords"
          @selection-change="updateHistorySelection"
          @open-media="openMediaDetail" />
      </div>

      <div v-show="mainTab === 'subscribe'" class="workspace-pane subscribe-pane">
        <SubscribeTab
          :api="api"
          :plugin-id="pluginId"
          :runtime="runtime"
          :active="active"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('subscribe')"
          :dirty="tabDirty"
          :saving="tabSaving"
          :failures="failuresByTab.subscribe"
          :loading="loading"
          :retrying-key="retryingHistoryKey"
          :deleting-key="deletingHistoryKey"
          :status-filter="historyStatus"
          @save="saveTabConfig"
          @stop-task="confirmStopTask"
          @refresh="loadPage"
          @query-change="onHistoryQueryChange"
          @clear="openClearHistory"
          @retry="confirmRetryHistory"
          @retry-failed="confirmRetryFailedHistory"
          @retry-selected="confirmRetrySelectedHistory"
          @mark-success="confirmMarkHistorySuccess"
          @delete="confirmDeleteHistory"
          @delete-records="confirmDeleteRecords"
          @selection-change="updateHistorySelection"
          @open-media="openMediaDetail" />
      </div>

      <div v-show="mainTab === 'download'" class="workspace-pane download-pane">
        <DownloadTab
          :api="api"
          :plugin-id="pluginId"
          :active="mainTab === 'download'"
          :offline-supported="offlineSupported"
          :backpressure="runtime.backpressure || {}"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('download')"
          :dirty="tabDirty"
          :saving="tabSaving"
          :failures="failuresByTab.download"
          :loading="loading"
          :retrying-key="retryingHistoryKey"
          :deleting-key="deletingHistoryKey"
          :status-filter="historyStatus"
          @save="saveTabConfig"
          @refresh="loadPage"
          @query-change="onHistoryQueryChange"
          @clear="openClearHistory"
          @retry="confirmRetryHistory"
          @retry-failed="confirmRetryFailedHistory"
          @retry-selected="confirmRetrySelectedHistory"
          @mark-success="confirmMarkHistorySuccess"
          @delete="confirmDeleteHistory"
          @delete-records="confirmDeleteRecords"
          @selection-change="updateHistorySelection"
          @open-media="openMediaDetail" />
      </div>

      <div v-show="mainTab === 'organize'" class="workspace-pane organize-pane">
        <OrganizeTab
          :api="api"
          :plugin-id="pluginId"
          :config="tabConfig"
          :options="tabOptions"
          :section="tabSection('organize')"
          :dirty="tabDirty"
          :saving="tabSaving"
          :failures="failuresByTab.organize"
          :loading="loading"
          :retrying-key="retryingHistoryKey"
          :deleting-key="deletingHistoryKey"
          :status-filter="historyStatus"
          @save="saveTabConfig"
          @refresh="loadPage"
          @query-change="onHistoryQueryChange"
          @clear="openClearHistory"
          @retry="confirmRetryHistory"
          @retry-failed="confirmRetryFailedHistory"
          @retry-selected="confirmRetrySelectedHistory"
          @mark-success="confirmMarkHistorySuccess"
          @delete="confirmDeleteHistory"
          @delete-records="confirmDeleteRecords"
          @selection-change="updateHistorySelection"
          @open-media="openMediaDetail" />
      </div>

      <div v-show="mainTab === 'strm'" class="workspace-pane strm-pane">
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
        <ChannelManager :api="api" :plugin-id="pluginId" :active="mainTab === 'channels'" />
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
      :title="immediateSearchDialogTitle"
      :loading="searchStarting"
      :confirm-text="selectedHistoryCount ? '搜索所选' : '搜索全部'"
      persistent
      @confirm="confirmImmediateSearch">
      <template v-if="selectedHistoryCount">
        确认立即搜索所选 {{ selectedHistoryCount }} 条失败记录的媒体？
        <v-alert type="info" variant="tonal" density="compact" class="mt-3">
          本次仅搜索所选失败记录的媒体，不会搜索其他订阅。
        </v-alert>
      </template>
      <template v-else>确认立即搜索全部订阅？</template>
    </ConfirmDialog>
    <ConfirmDialog
      v-model="retryVisible"
      title="恢复历史任务"
      alert-text="将重新检查目标文件、本地缓存和原分享，必要时重新执行跨盘转存及后处理。"
      confirm-text="确认恢复"
      :loading="Boolean(retryingHistoryKey)"
      persistent
      @confirm="retryHistory">
      确认恢复“{{ historyUpgradeLabel(retryingRecord ? {records: [retryingRecord]} : null) }}”的转存任务？
    </ConfirmDialog>
    <ConfirmDialog
      v-if="retryBatchVisible"
      v-model="retryBatchVisible"
      title="批量重试失败记录"
      icon="mdi-replay"
      icon-color="primary"
      :body="`将重试 ${retryBatchRecords.length} 条失败记录，期间会产生新的搜索与转存任务，是否继续？`"
      confirm-text="确认重试"
      confirm-color="primary"
      :loading="retryingHistoryKey === 'batch'"
      @confirm="retryFailedBatch" />
    <ConfirmDialog
      v-if="markSuccessVisible"
      v-model="markSuccessVisible"
      title="批量标记为成功"
      icon="mdi-check-decagram-outline"
      icon-color="warning"
      :body="`将把 ${markSuccessRecords.length} 条「待修复 / 待确认」记录直接标记为成功；之后落盘自检和后处理终态都不会再改写这些记录，是否继续？`"
      confirm-text="确认标记"
      confirm-color="warning"
      :loading="markingHistoryKey === 'batch'"
      @confirm="markHistorySuccess" />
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
    <v-dialog v-model="configVisible" attach="body" max-width="62rem" :fullscreen="isMobile" class="config-dialog">
      <Config
        v-if="configVisible"
        :api="api"
        :initial-config="configData"
        :show-switch="false"
        @close="configVisible = false" />
    </v-dialog>

    <ConfirmDialog
      v-if="clearVisible"
      v-model="clearVisible"
      title="清空失败记录"
      icon="mdi-delete-sweep-outline"
      icon-color="error"
      body="确认清理全部失败与待修复记录？处理中的记录不会被清理，网盘文件和 STRM 均会保留，此操作不可逆。后端清空是全局的，不按页签区分模块。"
      :options="[
        { key: 'clearPoints', label: '同时清空 HDHive/Dian115 已花费积分记录', color: 'warning' },
      ]"
      confirm-text="确认清空"
      confirm-color="error"
      :loading="clearing"
      @confirm="clearHistory" />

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

    <ConfirmDialog
      v-if="deleteVisible"
      v-model="deleteVisible"
      title="删除失败记录"
      icon="mdi-delete-outline"
      icon-color="error"
      :body="deletingRecordCount
        ? `确认删除所选 ${deletingRecordCount} 条失败记录？网盘文件和 STRM 均会保留。`
        : `确认删除“${deletingRecord?.file_name || '此记录'}”的失败记录？网盘文件和 STRM 均会保留。`"
      confirm-text="确认删除"
      confirm-color="error"
      :loading="Boolean(deletingHistoryKey)"
      @confirm="deleteHistory" />

    <v-snackbar v-model="fallbackVisible" :color="fallbackType" :style="snackbarTextStyle" location="top" timeout="3000">
      {{ fallbackMessage }}
    </v-snackbar>
  </div>
</template>

<script setup>
import {computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, provide, reactive, ref, watch} from "vue";
import {useDisplay} from "vuetify";

import ChannelManager from "./dashboard/ChannelManager.vue";
import DashboardPage from "./dashboard/DashboardPage.vue";
import SearchTab from "./tabs/SearchTab.vue";
import SubscribeTab from "./tabs/SubscribeTab.vue";
import DownloadTab from "./tabs/DownloadTab.vue";
import OrganizeTab from "./tabs/OrganizeTab.vue";
import StrmTab from "./tabs/StrmTab.vue";
import DriveTab from "./tabs/DriveTab.vue";
import {useHistoryPageData} from "../composables/usePageData.js";
import {useRuntimeData} from "../composables/useRuntimeData.js";
import {CACHE_CATEGORIES, useCacheActions} from "../composables/useCacheActions.js";
import {filterFailuresByTab} from "../utils/historyStage.js";
import {createTabSections} from "../config/tabFields.js";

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

// 全局转存暂停开关（原任务中心按钮，2026-11-05 随任务中心移除后收进「更多」菜单）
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

function handleMoreMenu(open) {
  if (open) void loadTransferPause()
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
const historyStatus = ref("失败")
const historyDirty = ref(true)
const historySelection = ref({ groupCount: 0, subscribeIds: [], targets: [] })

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

// 3.7.5：顶栏「刷新状态」——仪表盘页直接调 DashboardPage 暴露的
// refreshAll（overview + summary + 账户三路）；其余页签走工作台
// loadPage 刷新当前页数据（失败记录 / 任务）。
const dashboardRef = ref(null)
function refreshTopBar() {
  if (mainTab.value === "dashboard" && dashboardRef.value?.refreshAll) {
    dashboardRef.value.refreshAll()
    return
  }
  void loadPage()
}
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

function openDirectoryPicker(fieldKey, provider, isLocal = false) {
  directoryField.value = fieldKey
  directoryMode.value = isLocal ? "local" : "cloud";
  directoryProvider.value = String(provider || tabConfig.cloud_drive || "115")
  directoryInitialPath.value = String(tabConfig[fieldKey] || "/").trim() || "/"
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
const clearVisible = ref(false)
const clearing = ref(false)
const cacheVisible = ref(false)
const clearingCache = ref(false)
const retryingHistoryKey = ref("")
const retryVisible = ref(false)
const retryingRecord = ref(null)
const retryBatchVisible = ref(false)
const retryBatchRecords = ref([])
const markSuccessVisible = ref(false)
const markSuccessRecords = ref([])
const markingHistoryKey = ref("")
const deleteVisible = ref(false)
const deletingRecord = ref(null)
const deletingRecords = ref([])
const deletingRecordCount = ref(0)
const deletingHistoryKey = ref("")
const searchConfirmVisible = ref(false)
const searchStarting = ref(false)

function notify(text, type = "success") {
  const method = ["success", "info", "warning", "error"].includes(type) ? type : "success"
  fallbackMessage.value = text
  fallbackType.value = method
  fallbackVisible.value = true
}

const {
  failures,
  historyPage,
  loading,
  loadPage,
  updateHistoryQuery,
  clearHistory: clearHistoryRequest,
  deleteHistory: deleteHistoryRequest,
  deleteHistoryBatch: deleteHistoryBatchRequest,
} = useHistoryPageData(api, notify, props.pluginId)
const { clearCache: clearCacheRequest } = useCacheActions(api, props.pluginId)
let historyRefreshTimer = null

// 失败记录按 stage 分流到四页（utils/historyStage.js）：同一份 /page_data
// 数据在前端按 stage 切片；后端暂不支持按模块筛选，见 TabFailureTable 注释。
const failuresByTab = computed(() => ({
  search: filterFailuresByTab(failures.value, "search"),
  subscribe: filterFailuresByTab(failures.value, "subscribe"),
  download: filterFailuresByTab(failures.value, "download"),
  organize: filterFailuresByTab(failures.value, "organize"),
}))
const tabFailureCount = computed(() => ({
  search: failuresByTab.value.search.length,
  download: failuresByTab.value.download.length,
  organize: failuresByTab.value.organize.length,
}))

function scheduleHistoryRefresh() {
  historyDirty.value = true
  if (historyRefreshTimer !== null) {
    window.clearTimeout(historyRefreshTimer)
  }
  historyRefreshTimer = window.setTimeout(async () => {
    historyRefreshTimer = null
    if (historyDirty.value) {
      historyDirty.value = false
      await loadPage(false)
    }
  }, 180)
}

const {
  offlineSupported,
  runtime,
  active,
  startSync,
  stopSync: stopSyncRequest,
  stopTask: stopTaskRequest,
} = useRuntimeData(api, notify, props.pluginId, {
  onSettled: scheduleHistoryRefresh,
  onHistoryChanged: scheduleHistoryRefresh,
})

onMounted(() => {
  // v1.23.0：插件主页直接进失败记录页，首屏就按状态查服务端，默认只看失败。
  void updateHistoryQuery({status: "失败", page: 1})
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
  // 3.7.2：仪表盘↔页签切换时，nextTick 后把 .workspace-body 的
  // scrollTop 置 0（仪表盘很长，不置 0 会落到页签内容中间）；页签
  // 之间切换不置 0，保持现有行为。
  if (tab === "dashboard" || prev === "dashboard") {
    nextTick(() => {
      if (workspaceBodyRef.value) workspaceBodyRef.value.scrollTop = 0
    })
  }
})
onUnmounted(() => {
  if (historyRefreshTimer !== null) window.clearTimeout(historyRefreshTimer)
})

// HistoryTable 的筛选 chip（× 清除筛选）走 query-change 回来时，
// 同步 historyStatus，否则 chip 上仍显示旧筛选。
function onHistoryQueryChange(query) {
  historyStatus.value = String(query?.status ?? "")
  return updateHistoryQuery(query)
}

const stoppableTaskCount = computed(
  () => (runtime.tasks || []).filter((task) => ["queued", "running"].includes(task.status)).length,
)
// 订阅 Tab 角标：进行中的任务数（与 Dashboard.vue 的口径一致）。
const activeTaskCount = computed(
  () =>
    (runtime.tasks || []).filter((task) =>
      ["queued", "running", "stopping", "downloading", "transferring", "postprocessing"].includes(task.status),
    ).length,
)

// RuntimeCard 的停止单任务：只打开停止确认框，真正停止走 stopConfirmed。
function confirmStopTask(task) {
  stoppingTask.value = task || null
  stopVisible.value = true
}
const selectedHistoryCount = computed(() => Math.max(0, Number(historySelection.value.groupCount || 0)))
const immediateSearchLabel = computed(() =>
  selectedHistoryCount.value ? `搜索所选（${selectedHistoryCount.value}）` : "搜索全部",
)
const immediateSearchTitle = computed(() =>
  selectedHistoryCount.value ? `立即搜索所选 ${selectedHistoryCount.value} 条失败记录的媒体` : "立即搜索全部订阅",
)
const immediateSearchDialogTitle = computed(() => (selectedHistoryCount.value ? "搜索所选失败记录" : "搜索全部订阅"))

function updateHistorySelection(selection) {
  historySelection.value = {
    groupCount: Math.max(0, Number(selection?.groupCount || 0)),
    subscribeIds: Array.isArray(selection?.subscribeIds) ? [...selection.subscribeIds] : [],
    targets: Array.isArray(selection?.targets) ? [...selection.targets] : [],
  }
}

function openImmediateSearchConfirm() {
  searchConfirmVisible.value = true
}

async function confirmImmediateSearch() {
  if (searchStarting.value) return
  searchStarting.value = true
  try {
    const success = await startSync(historySelection.value)
    if (success) searchConfirmVisible.value = false
  } finally {
    searchStarting.value = false
  }
}

async function manualStarted(text) {
  notify(text)
  await loadPage(false)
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

function openMediaDetail(link) {
  window.location.hash = String(link).replace(/^#/, "")
}

function openClearHistory() {
  clearVisible.value = true
}

async function clearHistory({clearPoints}) {
  clearing.value = true
  try {
    const message = await clearHistoryRequest(false, clearPoints);
    clearVisible.value = false
    notify(message)
  } catch (e) {
    notify(e.message || "清空失败", "error")
  } finally {
    clearing.value = false
  }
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

function historyKey(record) {
  return [record.time, record.share_url, record.file_name].join("|")
}

function confirmRetryHistory(record) {
  retryingRecord.value = record
  retryVisible.value = true
}

async function retryHistory() {
  const record = retryingRecord.value
  if (!record || retryingHistoryKey.value) return
  retryingHistoryKey.value = historyKey(record)
  try {
    const result = await api.post(`plugin/${props.pluginId}/history/retry`, {
      time: record.time,
      share_url: record.share_url,
      file_name: record.file_name,
    })
    if (!result?.success) throw new Error(result?.message || "重试失败")
    await loadPage(false)
    retryVisible.value = false
    retryingRecord.value = null
    notify(result.message || "已重新提交处理")
  } catch (e) {
    notify(e.message || "重试失败", "error")
  } finally {
    retryingHistoryKey.value = ""
  }
}

function retryBatchIdentity(record) {
  return {
    time: record?.time,
    share_url: record?.share_url,
    file_name: record?.file_name,
  }
}

function confirmRetryFailedHistory(payload) {
  const records = (payload?.records || []).map(retryBatchIdentity)
  if (!records.length) {
    notify("没有可重试的失败记录", "warning")
    return
  }
  retryBatchRecords.value = records
  retryBatchVisible.value = true
}

function confirmRetrySelectedHistory(payload) {
  const records = (payload?.records || []).map(retryBatchIdentity)
  if (!records.length) {
    notify("所选记录没有可重试项", "warning")
    return
  }
  retryBatchRecords.value = records
  retryBatchVisible.value = true
}

// 后端单次上限 20 条，超出时前端分批串行提交，避免整批被拒。
const RETRY_BATCH_CHUNK_SIZE = 20

async function retryFailedBatch() {
  const records = retryBatchRecords.value
  if (!records.length || retryingHistoryKey.value) return
  retryingHistoryKey.value = "batch"
  try {
    let submitted = 0
    let skipped = 0
    for (let index = 0; index < records.length; index += RETRY_BATCH_CHUNK_SIZE) {
      const chunk = records.slice(index, index + RETRY_BATCH_CHUNK_SIZE)
      const result = await api.post(`plugin/${props.pluginId}/history/retry_batch`, { records: chunk })
      if (!result?.success) throw new Error(result?.message || "批量重试失败")
      const data = result?.data || {}
      submitted += Number(data.submitted ?? 0)
      skipped += Number(data.skipped ?? 0)
    }
    notify(`已提交 ${submitted} 条，跳过 ${skipped} 条`)
    retryBatchVisible.value = false
    retryBatchRecords.value = []
    await loadPage(false)
  } catch (e) {
    notify(e.message || "批量重试失败", "error")
  } finally {
    retryingHistoryKey.value = ""
  }
}

// 后端单次上限 2000 条，前端按 200 条串行提交，避免整批被拒。
const MARK_SUCCESS_CHUNK_SIZE = 200

function markSuccessIdentity(record) {
  return {
    record_id: record?.record_id,
    time: record?.time,
    share_url: record?.share_url,
    file_name: record?.file_name,
    tmdb_id: record?.tmdb_id,
    season: record?.season,
    episode: record?.episode,
  }
}

function confirmMarkHistorySuccess(payload) {
  const records = (payload?.records || []).map(markSuccessIdentity)
  if (!records.length) {
    notify("所选记录没有可标记的待修复/待确认项", "warning")
    return
  }
  markSuccessRecords.value = records
  markSuccessVisible.value = true
}

async function markHistorySuccess() {
  const records = markSuccessRecords.value
  if (!records.length || markingHistoryKey.value) return
  markingHistoryKey.value = "batch"
  try {
    let updated = 0
    let skipped = 0
    for (let index = 0; index < records.length; index += MARK_SUCCESS_CHUNK_SIZE) {
      const chunk = records.slice(index, index + MARK_SUCCESS_CHUNK_SIZE)
      const result = await api.post(`plugin/${props.pluginId}/history/mark_success`, { records: chunk })
      if (!result?.success) throw new Error(result?.message || "批量标记成功失败")
      const data = result?.data || {}
      updated += Number(data.updated ?? 0)
      skipped += Number(data.skipped ?? 0)
    }
    notify(`已标记 ${updated} 条为成功${skipped ? `，跳过 ${skipped} 条` : ""}`)
    markSuccessVisible.value = false
    markSuccessRecords.value = []
    await loadPage(false)
  } catch (error) {
    notify(error.message || "批量标记成功失败", "error")
  } finally {
    markingHistoryKey.value = ""
  }
}

function confirmDeleteHistory(record) {
  if (record?.status === "处理中") {
    notify("任务仍在处理，完成后才能删除失败记录", "warning")
    return
  }
  deletingRecord.value = record
  deletingRecords.value = []
  deletingRecordCount.value = 0
  deleteVisible.value = true
}

function confirmDeleteRecords({ records, recordCount }) {
  const deletableRecords = (records || []).filter(
    (record) => record?.status !== "处理中",
  )
  if (!deletableRecords.length) {
    notify("所选记录没有可删除的失败记录", "warning")
    return
  }
  deletingRecord.value = null
  deletingRecords.value = deletableRecords
  deletingRecordCount.value = Number(recordCount || deletableRecords.length)
  deleteVisible.value = true
}

async function deleteHistory() {
  const batch = deletingRecordCount.value > 0
  const record = deletingRecord.value
  if (!batch && !record) return
  deletingHistoryKey.value = batch ? "batch" : historyKey(record)
  try {
    const message = batch
      ? await deleteHistoryBatchRequest(deletingRecords.value)
      : await deleteHistoryRequest(record)
    deleteVisible.value = false
    deletingRecord.value = null
    deletingRecords.value = []
    deletingRecordCount.value = 0
    notify(message)
  } catch (e) {
    notify(e.message || "删除失败", "error")
  } finally {
    deletingHistoryKey.value = ""
  }
}

</script>

<style scoped>
/* #46 §6：上游结构样式——plain Vuetify，不自研类名。滚动骨架：全站唯一
   滚动区是 .workspace-body（顶栏与 Tab 栏固定在外层 flex 列里，不跟内容
   走）；不锁 html/body 滚动，表格与卡片内部不另设滚动区。 */
.cloud-app-page {
  display: flex;
  box-sizing: border-box;
  min-width: 0;
  height: 100%;
  max-height: 100%;
  min-height: 0;
  flex-direction: column;
  gap: 12px;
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
.app-identity,
.app-actions {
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
  white-space: nowrap;
}

.app-actions {
  flex: 0 0 auto;
  gap: 6px;
}

.app-actions :deep(.v-btn) {
  min-height: 34px;
  padding-inline: 10px;
  font-size: 0.8rem;
}

.workspace-tabs-wrap {
  flex: 0 0 auto;
  min-width: 0;
  /* 3.7.3：页签栏左右留白，与顶栏 / 内容区同一 gutter（16px，≤959px 12px）；
     它在唯一滚动区内 sticky，padding 盖住下方滚过的内容，不贴边。 */
  padding-inline: 16px;
  /* 3.7.2：页签栏在 .workspace-body 内 sticky 吸顶——仪表盘区与
     页签内容都很长，往下翻时页签仍留在视口顶可达；底色盖住下方滚过
     的内容，不用 fixed Dock。 */
  position: sticky;
  top: 0;
  z-index: 2;
  background: rgb(var(--v-theme-background));
}

.workspace-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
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
  /* 3.7.3：页签视图左右留白——此前只有 2px，全宽贴边；与顶栏 / 页签栏 /
     仪表盘同一 gutter（16px，≤959px 12px），不靠宿主 .v-container。 */
  padding: 4px 16px 24px;
}

.workspace-pane :deep(.tab-pane) {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.dialog-card {
  box-shadow: 0 16px 40px rgba(0, 0, 0, 0.16);
}

@media (max-width: 959px) {
  .cloud-app-page {
    gap: 0;
  }

  .app-header {
    align-items: flex-start;
    padding-inline: 12px;
  }

  .app-actions {
    gap: 4px;
  }

  .app-actions :deep(.v-btn) {
    min-width: 36px;
    padding-inline: 6px;
  }

  .app-actions :deep(.v-btn__prepend) {
    margin: 0;
  }

  .action-label {
    display: none;
  }

  .app-actions :deep(.settings-action) {
    min-width: 36px;
    padding-inline: 6px;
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
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .app-identity p {
    display: none;
  }

  .manual-action,
  .settings-action {
    display: none;
  }

  .app-actions {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .app-actions :deep(.v-btn) {
    min-width: 32px;
    width: 32px;
    height: 32px;
    padding: 0;
    border-radius: 50%;
  }

  .app-actions :deep(.sync-action) {
    color: rgb(var(--v-theme-primary));
  }

  .app-actions :deep(.sync-action-active) {
    color: rgb(var(--v-theme-warning));
  }
}

/* #46 移动端：7 个页签必须可达——显式箭头 + 触控高度 44px。 */
@media (max-width: 959px) {
  .workspace-tabs-wrap {
    overflow: hidden;
    /* 3.7.3：窄屏 gutter 12px（390px 下内容左右留 12px，不贴边）。 */
    padding-inline: 12px;
  }
  .workspace-pane {
    padding-inline: 12px;
  }
  .workspace-tabs-wrap :deep(.v-slide-group__prev),
  .workspace-tabs-wrap :deep(.v-slide-group__next) {
    min-width: 40px;
    height: 44px;
  }
  .workspace-tabs-wrap :deep(.v-tab) {
    min-width: auto;
    padding: 0 12px;
    height: 44px;
    font-size: 13px;
  }
  .workspace-body {
    padding-bottom: calc(72px + env(safe-area-inset-bottom, 0px));
  }
  /* 手机上操作按钮只留图标，标题区不被挤爆。 */
  .app-actions .action-label {
    display: none;
  }
  .app-actions :deep(.v-btn) {
    min-width: 40px;
    padding-inline: 8px;
  }
  .app-header {
    gap: 8px;
  }
  .app-identity p {
    display: none;
  }
}
</style>
