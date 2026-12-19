<template>
  <!-- 3.9.10：设置页按复刻原型（.topbar/.sidebar/.segbar/.stage-scroll/
    .dock + .sgroup/.srow/.switch/.field/.btn/.badge，见
    styles/csx-prototype.css）；Vuetify 只剩薄壳 v-icon，提示走原型
    .toast，不再用 v-snackbar/v-dialog 等。 -->
  <div ref="configRootRef" class="cloud-subscribe-config csx-scope" :class="{ 'config-page-mode': pageMode }">
    <div class="config-shell">
      <div class="config-layout config-body">
        <!-- 左侧通顶侧边栏：融合品牌标题，结构化层级与精致底座 -->
    <ConfigSidebar
      ref="sidebarRef"
      :nav-groups="navGroups"
      :active-tab="activeTab"
      :is-mobile="isMobile"
      :section-counts="sectionSwitchCounts"
      :section-counts-ready="sectionCountsReady"
      :section-first-switch="sectionFirstSwitch"
      :search-query="searchQuery"
      :search-results="searchResults"
      @update:search-query="searchQuery = $event"
      @search-select="onSearchSelect"
      :show-switch="showSwitch"
      :dirty="isDirty"
      @back-to-overview="requestExit('back-to-overview')"
      @nav-click="onNavClick"
      @switch="emit('switch')"
      @close="requestExit('close')" />

        <!-- 右侧主界面 -->
        <main class="config-main">
          <!-- 3.8.1：复刻原型设置页顶栏——固定标题“网盘订阅助手”+
            同步状态徽章（蓝 已同步 / 琥珀 有未保存修改）+ 副标题；右侧：
            还原更改（subtle sm，仅 dirty）/ 返回详情（subtle sm，仅
            showSwitch）/ 返回总览（primary sm）/ 关闭（ghost 圆形）。
            旧顶栏显示当前分组名 + v-chip 徽标 + 文本按钮，已按原型替换。 -->
          <!-- 3.9.8：复刻原型设置页顶栏 .topbar——齿轮 app-ico + 固定标题
            “网盘订阅助手”+ 同步徽章（蓝 已同步 / 琥珀 有未保存修改）
            + 副标题；右侧：还原更改（仅 dirty）/ 返回总览（primary sm）/
            关闭（ghost 圆形）。按原型删“返回详情”按钮。 -->
          <header class="topbar config-main-header">
            <span class="app-ico">
              <v-icon icon="mdi-cog" size="21" />
            </span>
            <div class="titles">
              <h1>
                <span class="config-title-text">网盘订阅助手</span>
                <span :class="['badge', isDirty ? 'amber' : 'blue']">
                  {{ isDirty ? "有未保存修改" : "已同步" }}
                </span>
              </h1>
              <div class="sub">支持 ⌘K 快速检索全部配置项 · ⌘S 一键保存 · 自动保护未保存变更</div>
            </div>
            <div class="actions">
              <button
                v-if="isDirty"
                type="button"
                class="btn subtle sm"
                title="放弃未保存的修改，回到上次保存的状态"
                @click="restoreConfig">
                <v-icon size="15" icon="mdi-restore" />
                <span>还原更改</span>
              </button>
              <button
                type="button"
                class="btn primary sm"
                title="返回总览"
                @click="requestExit('back-to-overview')">
                <v-icon size="15" icon="mdi-arrow-left" />
                <span>返回总览</span>
              </button>
              <button type="button" class="btn ghost icon" title="关闭" @click="requestExit('close')">
                <v-icon size="18" icon="mdi-close" />
              </button>
            </div>
          </header>

          <!-- 3.8.1：订阅同步子页切换条（AppleSegmentedControl）——复刻原型
            .segbar：顶栏之下、内容区之上的独立分段器行（padding 0 22px），
            不再塞进滚动内容区里。
            3.9.7 P1-10：通用化——6 组 16 子页除订阅同步外其余 12 子页
            也走同一条 segbar（网盘整理/驱动、STRM 生成/分享清理/Emby
            反代、渠道管理/签到/洗版、缓存清理/数据增强/高级配置）；单页
            分组（基础设置）按原型不渲染 segbar（pages.length <= 1 时隐藏）。 -->
          <div v-if="currentSubViews.length > 1" class="segbar">
            <AppleSegmentedControl v-model="configSubView" :items="currentSubViews" />
          </div>

          <!-- 3.9.8：内容区按原型 .stage + .stage-scroll——搜索改为左栏下拉
            定位（见 ConfigSidebar），不再整区替换；子页内容直接挂在滚动区里。 -->
          <div class="stage config-main-body">
            <div ref="stageScrollRef" class="stage-scroll">
                <SearchChannelsPage
                  v-if="currentSection?.value === 'subscribe-sync' && configSubView === 'channels'"
                  :api="api"
                  :plugin-id="resolvedPluginId"
                  :config="config"
                  :options="options"
                  :section="currentSection"
                  :refreshing-accounts="refreshingAccounts"
                  :testing-source="testingSource"
                  :testing-auto-subscribe="testingAutoSubscribe"
                  :testing-proxy="testingProxy"
                  :testing-auto-subscribe-proxy="testingAutoSubscribeProxy"
                  :hdhive-oauth-action="hdhiveOauthAction"
                  @scan="openQrCode"
                  @browse-directory="openDirectoryPicker"
                  @test-source="openSourceTest"
                  @test-auto-subscribe="testAutoSubscribe"
                  @test-proxy="testSearchProxy"
                  @test-auto-subscribe-proxy="testAutoSubscribeProxy"
                  @refresh-account="refreshAccount"
                  @hdhive-oauth-start="startHdhiveOAuth"
                  @hdhive-oauth-exchange="exchangeHdhiveOAuth"
                  @checkin-result="handleCheckinResult"
                  @copy-text="copyText"
                  @load-options="loadDynamicOptions"
                  @refresh-options="refreshDynamicOptions"
                  @notify="notify"
                  @save="save"
                  @goto-tg-monitor="gotoTgMonitor" />
                <!-- 3.9.4：下载转存页扁平 6 组全在 DownloadTransferPage 里
                  （内层 ConfigSection 渲染后 3 组）；下面原来独立挂的
                  tabDownloadSection ConfigSection 已删，不再两处拼接。 -->
                <DownloadTransferPage
                  v-else-if="currentSection?.value === 'subscribe-sync' && configSubView === 'transfer'"
                  :api="api"
                  :plugin-id="resolvedPluginId"
                  :config="config"
                  :options="options"
                  :section="tabDownloadSection"
                  :refreshing-accounts="refreshingAccounts"
                  :testing-source="testingSource"
                  :testing-auto-subscribe="testingAutoSubscribe"
                  :testing-proxy="testingProxy"
                  :testing-auto-subscribe-proxy="testingAutoSubscribeProxy"
                  :hdhive-oauth-action="hdhiveOauthAction"
                  @scan="openQrCode"
                  @browse-directory="openDirectoryPicker"
                  @test-source="openSourceTest"
                  @test-auto-subscribe="testAutoSubscribe"
                  @test-proxy="testSearchProxy"
                  @test-auto-subscribe-proxy="testAutoSubscribeProxy"
                  @refresh-account="refreshAccount"
                  @hdhive-oauth-start="startHdhiveOAuth"
                  @hdhive-oauth-exchange="exchangeHdhiveOAuth"
                  @checkin-result="handleCheckinResult"
                  @copy-text="copyText"
                  @load-options="loadDynamicOptions"
                  @refresh-options="refreshDynamicOptions"
                  @notify="notify"
                  @save="save" />
                <template v-else-if="currentSection?.value === 'strm-gen' && configSubView === 'clean'">
                  <ShareCleanupSection
                    :api="api"
                    :plugin-id="resolvedPluginId"
                    :config="config"
                    @scan-cleanup="shareCleanerRef?.runScan()"
                    @execute-cleanup="shareCleanerRef?.runExecute()">
                    <ShareStrmCleaner ref="shareCleanerRef" :api="api" :plugin-id="resolvedPluginId" />
                  </ShareCleanupSection>
                </template>
                <!-- 3.9.7 P1-11：系统配置·缓存清理子页（banner + 4 卡片）。 -->
                <CacheCleanupSection
                  v-else-if="currentSection?.value === 'system' && configSubView === 'cache'"
                  :api="api"
                  :plugin-id="resolvedPluginId"
                  @notify="notify" />
                <ConfigSection
                  v-else-if="currentSection?.value === 'subscribe-sync' && (configSubView === 'manage' || configSubView === 'rank')"
                  :section="subscribeSubSection"
                  :config="config"
                  :options="options"
                  :api="api"
                  :refreshing-accounts="refreshingAccounts"
                  :testing-source="testingSource"
                  :testing-auto-subscribe="testingAutoSubscribe"
                  :testing-proxy="testingProxy"
                  :testing-auto-subscribe-proxy="testingAutoSubscribeProxy"
                  :hdhive-oauth-action="hdhiveOauthAction"
                  @scan="openQrCode"
                  @browse-directory="openDirectoryPicker"
                  @test-source="openSourceTest"
                  @test-auto-subscribe="testAutoSubscribe"
                  @test-proxy="testSearchProxy"
                  @test-auto-subscribe-proxy="testAutoSubscribeProxy"
                  @refresh-account="refreshAccount"
                  @hdhive-oauth-start="startHdhiveOAuth"
                  @hdhive-oauth-exchange="exchangeHdhiveOAuth"
                  @checkin-result="handleCheckinResult"
                  @copy-text="copyText"
                  @load-options="loadDynamicOptions"
                  @refresh-options="refreshDynamicOptions"
                  @open-doctor="doctorVisible = true"
                  @notify="notify" />
                <!-- 3.9.7 P1-10：其余分组的子页（网盘整理/驱动、STRM 生成/
                  Emby 反代、渠道管理/签到/洗版、数据增强/高级配置、基础设置）
                  按子页切片渲染，不再扁平拼接整组。 -->
                <ConfigSection
                  v-else-if="currentSubSection"
                  :section="currentSubSection"
                  :config="config"
                  :options="options"
                  :api="api"
                  :refreshing-accounts="refreshingAccounts"
                  :testing-source="testingSource"
                  :testing-auto-subscribe="testingAutoSubscribe"
                  :testing-proxy="testingProxy"
                  :testing-auto-subscribe-proxy="testingAutoSubscribeProxy"
                  :hdhive-oauth-action="hdhiveOauthAction"
                  @scan="openQrCode"
                  @browse-directory="openDirectoryPicker"
                  @test-source="openSourceTest"
                  @test-auto-subscribe="testAutoSubscribe"
                  @test-proxy="testSearchProxy"
                  @test-auto-subscribe-proxy="testAutoSubscribeProxy"
                  @refresh-account="refreshAccount"
                  @hdhive-oauth-start="startHdhiveOAuth"
                  @hdhive-oauth-exchange="exchangeHdhiveOAuth"
                  @checkin-result="handleCheckinResult"
                  @copy-text="copyText"
                  @load-options="loadDynamicOptions"
                  @refresh-options="refreshDynamicOptions"
                  @open-doctor="doctorVisible = true"
                  @notify="notify" />
                <ConfigSection
                  v-else-if="currentSection"
                  :section="currentSection"
                  :config="config"
                  :options="options"
                  :api="api"
                  :refreshing-accounts="refreshingAccounts"
                  :testing-source="testingSource"
                  :testing-auto-subscribe="testingAutoSubscribe"
                  :testing-proxy="testingProxy"
                  :testing-auto-subscribe-proxy="testingAutoSubscribeProxy"
                  :hdhive-oauth-action="hdhiveOauthAction"
                  @scan="openQrCode"
                  @browse-directory="openDirectoryPicker"
                  @test-source="openSourceTest"
                  @test-auto-subscribe="testAutoSubscribe"
                  @test-proxy="testSearchProxy"
                  @test-auto-subscribe-proxy="testAutoSubscribeProxy"
                  @refresh-account="refreshAccount"
                  @hdhive-oauth-start="startHdhiveOAuth"
                  @hdhive-oauth-exchange="exchangeHdhiveOAuth"
                  @checkin-result="handleCheckinResult"
                  @copy-text="copyText"
                  @load-options="loadDynamicOptions"
                  @refresh-options="refreshDynamicOptions"
                  @open-doctor="doctorVisible = true"
                  @notify="notify" />
            </div>
          </div>

          <!-- 3.8.1：设置页底部 Dock（复刻原型，与首页同一样式）：
            左侧粉色“智能体检” / 中间 spacer / 右侧 tonal“全量生成STRM”
            + primary#btn-save“保存配置”（全页唯一保存入口）。
            旧 Dock 的“还原更改”已移到顶栏（dirty 才显示）；“清理缓存”
            随之失去唯一 UI 入口（见最终报告，待 Howard 定夺）；
            “全量同步”不保留——与首页 Dock“立即搜索”同为
            POST sync/start，入口在首页。 -->
          <!-- 3.9.8：设置页底部 Dock 按原型 .dock——左侧粉色“智能体检” /
            中间 spacer / 右侧 tonal“全量生成STRM” + primary#btn-save
            “保存配置”（全页唯一保存入口）。 -->
          <footer class="dock">
            <button type="button" class="btn pink" title="智能体检" @click="doctorVisible = true">
              <v-icon size="15" icon="mdi-heart-pulse" />
              <span>智能体检</span>
            </button>
            <span class="spacer" />
            <button
              type="button"
              class="btn tonal"
              :disabled="fullStrmRunning"
              title="全量生成STRM"
              @click="fullStrm">
              <v-icon size="15" icon="mdi-file-video-outline" />
              <span>全量生成STRM</span>
            </button>
            <button
              id="btn-save"
              type="button"
              class="btn primary"
              :disabled="saving"
              title="保存配置"
              @click="save">
              <v-icon size="15" icon="mdi-content-save-check-outline" />
              <span>{{ saving ? "正在保存配置" : "保存配置" }}</span>
            </button>
          </footer>
        </main>
      </div>
    </div>
    <!-- 3.8.1：智能体检弹窗（DoctorDialog，复用 DriveTab 的 DoctorPanel，
      打开即自动体检；此前未在设置页挂载）。 -->
    <DoctorDialog v-model="doctorVisible" :api="api" :plugin-id="resolvedPluginId" />
    <!-- 3.9.13：脏守卫确认（115STRM pendingExitEvent 同款最小版）——
      退出时有未保存修改先拦下；保存并退出（save() 成功才退出，失败
      留页）或放弃修改退出；取消则留在页内。 -->
    <ConfirmDialog
      v-model="unsavedDialog"
      title="有未保存的修改"
      body="退出将丢失未保存的修改。保存后退出，或放弃修改直接退出。"
      confirm-text="保存并退出"
      :loading="saving"
      @confirm="saveAndLeave">
      <button type="button" class="btn ghost sm" :disabled="saving" @click="discardAndLeave">
        放弃修改并退出
      </button>
    </ConfirmDialog>
    <QrCodeDialog v-show="qrVisible" v-model="qrVisible" :api="api" :provider="qrProvider" :plugin-id="resolvedPluginId" @success="handleQrSuccess" />
    <DirectoryDialog
      v-show="directoryVisible"
      v-model="directoryVisible"
      :api="api"
      :mode="directoryMode"
      :provider="directoryProvider"
      :initial-path="directoryInitialPath"
      @select="selectDirectory" />
    <ConfigSourceTestDialog
      v-model="sourceTestVisible"
      :source-test="sourceTest"
      :source-names="sourceNames"
      :searching-tmdb="searchingTmdb"
      :tmdb-searched="tmdbSearched"
      :tmdb-candidates="tmdbCandidates"
      :selected-tmdb-id="selectedTmdbId"
      :testing-source="testingSource"
      :test-result="testResult"
      :test-submitted="testSubmitted"
      :test-error="testError"
      :test-elapsed="testElapsed"
      :test-resource-types="testResourceTypes"
      :test-fansubs="testFansubs"
      v-model:selected-test-resource-type="selectedTestResourceType"
      v-model:selected-test-fansub="selectedTestFansub"
      :filtered-test-items="filteredTestItems"
      :previewing-url="previewingUrl"
      @search-tmdb="searchTmdbCandidates"
      @test-source="testSource"
      @preview-resource="previewResource"
      @copy-text="copyText"
      @confirm-unlock="confirmUnlock" />
    <ConfigAutoSubscribeTestDialog
      v-model="autoSubscribeTestVisible"
      :provider-name="autoSubscribeProviderNames[autoSubscribeTestProvider] || '榜单'"
      :loading="autoSubscribeTestLoading"
      :error="autoSubscribeTestError"
      :result="autoSubscribeTestResult"
      :message="autoSubscribeTestMessage"
      :items="autoSubscribeTestItems" />
    <ConfigResourcePreviewDialog
      v-model="previewVisible"
      :preview-meta="previewMeta"
      :preview-items="previewItems"
      :preview-breadcrumbs="previewBreadcrumbs"
      :preview-loading="previewLoading"
      :preview-error="previewError"
      @copy-text="copyText"
      @open-folder="openPreviewFolder"
      @open-breadcrumb="openPreviewBreadcrumb" />
    <ConfigUnlockDialog
      v-model="unlockVisible"
      :unlock-item="unlockItem"
      :unlocking="unlocking"
      :unlock-error="unlockError"
      @confirm-unlock="unlockResource" />
    <!-- 3.9.10：提示改原型 .toast（自研，替代 v-snackbar；3.5 秒自动收起，
      见 script 的 notify 定时器）。 -->
    <div class="toast" :class="{ show: messageVisible }" role="status">{{ message }}</div>
  </div>
</template>

<script setup>
import {computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch} from "vue";
import {useDisplay} from "vuetify";
// 3.8.1：复刻主题进联邦图（见 src/theme.js；main.js 只覆盖本地预览）。
import "../theme.js";
// 3.9.8：设置页视觉已按复刻原型重做（styles/csx-prototype.css 的
// .topbar/.sidebar/.segbar/.stage-scroll/.dock + .sgroup/.srow/.switch/
// .field/.btn/.badge）；Vuetify 只剩薄壳 v-icon，3.9.10 起提示也走原型 .toast。
// 3.8.0：115STRM 式 Apple 主题回归（main.js 导入 styles/csx-theme.css，
// 根节点挂 .csx-scope）；订阅同步下的搜索渠道 / 下载转存是独立子页。
import AppleSegmentedControl from "./ui/AppleSegmentedControl.vue";
import ConfigSection from "./config/ConfigSection.vue";
import ConfigSidebar from "./config/ConfigSidebar.vue";
import DownloadTransferPage from "./config/DownloadTransferPage.vue";
import SearchChannelsPage from "./config/SearchChannelsPage.vue";
import ShareCleanupSection from "./config/ShareCleanupSection.vue";
import CacheCleanupSection from "./config/CacheCleanupSection.vue";
import ShareStrmCleaner from "./dashboard/ShareStrmCleaner.vue";
import ConfigSourceTestDialog from "./config/ConfigSourceTestDialog.vue";
import ConfigAutoSubscribeTestDialog from "./config/ConfigAutoSubscribeTestDialog.vue";
import ConfigResourcePreviewDialog from "./config/ConfigResourcePreviewDialog.vue";
import ConfigUnlockDialog from "./config/ConfigUnlockDialog.vue";
import { canPreviewResource, previewResourceKey } from "../utils/sourceTestHelpers.js";
import {createConfigSections, taskSubViewsFor, taskSubSection} from "../config/fields.js";
import {createTabSections, SUBSCRIBE_SYNC_SUBVIEWS, subscribeSyncSubSections} from "../config/tabFields.js";
// 3.8.3：宿主主题同步——暗色/透明覆盖写在 .csx-scope[data-csx-theme]
// 选择器上，由本 composable 把宿主主题（3.8.5 起走官方 SDK v1
// environment，三重信号只在 SDK 不可用时作 fallback）同步到根元素
//（与 CsxWindow 各挂一个，见 useCsxHostTheme.js）。
import { useCsxHostTheme } from "../composables/useCsxHostTheme.js";

const DoctorDialog = defineAsyncComponent(() => import("./dialogs/DoctorDialog.vue"));
const ConfirmDialog = defineAsyncComponent(() => import("./dialogs/ConfirmDialog.vue"));
const QrCodeDialog = defineAsyncComponent(() => import("./dialogs/QrCodeDialog.vue"))
const DirectoryDialog = defineAsyncComponent(() => import("./dialogs/DirectoryDialog.vue"));

const props = defineProps({
  api: { type: [Object, Function], required: true },
  initialConfig: { type: Object, default: () => ({}) },
  pluginId: {type: String, default: ""},
  sourcePluginId: {type: String, default: ""},
  showSwitch: { type: Boolean, default: true },
  // 3.9.13：页模式——工作台 / 独立仪表盘把 Config 与 CsxWindow 同级
  // 页切换时传 true：根节点铺满挂载区（见末尾 .config-page-mode），
  // 不再按弹窗尺寸；齿轮链直挂仍走默认 false，弹窗尺寸与 layout
  // 上报一行不动。
  pageMode: { type: Boolean, default: false },
  // 3.8.5：宿主把官方 SDK v1 经 :host-sdk 传给联邦入口组件（见
  // PluginHostProps.hostSdk）；主题同步改走 SDK 的 environment 能力。
  hostSdk: { type: Object, default: null },
  // 3.9.8：配置深链——首页 8 格 / 系统状态行发 open-config
  // {section, page}（原型 openConfig(sec, page) 的 sec|page 口径），
  // 挂载方经这两个 props 直传；Config 在挂载时（及 props 变化时）
  // 直达对应分组/子页，不再只能开在默认分组。
  initialSection: { type: String, default: "" },
  initialPage: { type: String, default: "" },
})
const emit = defineEmits(["save", "close", "switch", "layout", "back-to-overview"])

// 3.8.1：宿主主题同步挂在设置页根元素上（.cloud-subscribe-config）。
const configRootRef = ref(null);
// 3.8.5：显式 hostSdk 优先于 inject('moviepilot:sdk')。
useCsxHostTheme(configRootRef, props.hostSdk);
const api = props.api

// 3.9.14：插件 id 集中解析——页模式两处挂载（工作台/独立仪表盘）不传
// plugin-id，prop 默认 ""；此前模板把裸 pluginId 直传给子组件，
// ShareStrmCleaner 据此拼出 plugin//share_cleanup/...，宿主回 404
// 弹全局红 toast（真机 3 次复现）。模板只传解析值，不再传裸 prop。
const resolvedPluginId = computed(() => props.pluginId || props.sourcePluginId || "CloudSubscribeX")

const pluginDetail = ref(null);

/** 将 raw.githubusercontent.com 插件地址转换为可访问的 GitHub 项目主页（对齐 MoviePilot 平台 PluginCard.vue 逻辑） */
function normalizePluginRepoUrl(repoUrl) {
  if (!repoUrl || typeof repoUrl !== "string" || !repoUrl.includes("raw.githubusercontent.com")) return repoUrl || "";
  try {
    const rawUrl = new URL(repoUrl);
    const [user, repo] = rawUrl.pathname.split("/").filter(Boolean);
    if (user && repo) return `https://github.com/${user}/${repo}`;
  } catch (error) {
    console.error(error);
  }
  return repoUrl;
}

function hasRemoteRepoUrl(plugin) {
  return Boolean(plugin?.repo_url && !plugin.repo_url.startsWith("local://"));
}

function resolvePluginPageUrl(plugin) {
  if (!plugin) return "";
  const url = hasRemoteRepoUrl(plugin) ? normalizePluginRepoUrl(plugin.repo_url) : plugin.author_url;
  return url || plugin.author_url || "";
}

async function fetchMarketPlugin(pluginId) {
  if (!pluginId) return null;
  try {
    const marketPlugins = await props.api.get("plugin/", {
      params: {state: "market", force: false},
    });
    const list = Array.isArray(marketPlugins?.data)
      ? marketPlugins.data
      : Array.isArray(marketPlugins)
        ? marketPlugins
        : [];
    return list.find((p) => p.id === pluginId) || null;
  } catch (error) {
    console.error("从插件市场获取插件详情失败:", error);
    return null;
  }
}

async function fetchInstalledPluginDetail() {
  const currentPluginId = resolvedPluginId.value;
  // 3.9.14：不再调宿主 GET plugin/history/{id}——该端点按宿主文档对未识别
  // 的插件回 404（unknown plugins return 404），而宿主 Api 拦截器会把任何
  // 失败请求都弹成全局红 toast（本地 try/catch 拦不住），进配置中心即触发，
  // 就是 3.9.9 起未定位的那枚“Not Found”。本函数要的详情（版本/作者/仓库
  // 地址）市场列表同一份就有，直接走市场列表，不再经过 history。
  const marketPlugin = await fetchMarketPlugin(currentPluginId);
  if (marketPlugin) {
    pluginDetail.value = marketPlugin;
  }
}

onMounted(() => {
  fetchInstalledPluginDetail();
});

const pluginVersion = computed(() => {
  return (
    pluginDetail.value?.plugin_version ||
    props.initialConfig?.plugin_version ||
    props.initialConfig?.version ||
    ""
  );
});

const pluginAuthor = computed(() => {
  return pluginDetail.value?.plugin_author || props.initialConfig?.plugin_author || "";
});

const authorUrl = computed(() => {
  return pluginDetail.value?.author_url || props.initialConfig?.author_url || "";
});

const repoUrl = computed(() => {
  if (pluginDetail.value) {
    const pageUrl = resolvePluginPageUrl(pluginDetail.value);
    if (pageUrl) return pageUrl;
  }
  const initial = props.initialConfig || {};
  const rawRepo = initial.repo_url && !initial.repo_url.startsWith("local://") ? initial.repo_url : "";
  if (rawRepo) return normalizePluginRepoUrl(rawRepo);
  return "";
});

const issuesUrl = computed(() => {
  const base = repoUrl.value;
  if (!base) return "";
  try {
    const parsed = new URL(base);
    const segments = parsed.pathname.split("/").filter(Boolean);
    if (segments.length >= 2) {
      return `${base.replace(/\/+$/, "")}/issues`;
    }
  } catch {
    // ignore
  }
  return "";
});
let display = null;
try {
  display = useDisplay();
} catch {
  display = null;
}
const isMobile = computed(() => (display?.smAndDown?.value ?? false) || (typeof window !== "undefined" && window.innerWidth <= 768));
const config = reactive(JSON.parse(JSON.stringify(props.initialConfig || {})))
// 3.9.8：深链口径映射——原型 sec（basic/sub/cloud/strm/extra/system）
// → Config 分组值；原型 page（search/download 等）→ 子页值；Config
// 自己的分组/子页值也直接接受。非法值不抛错：分组非法则回默认分组，
// 子页非法则回该分组第一子页。
const DEEP_LINK_SECTIONS = Object.freeze({
  basic: "basic",
  sub: "subscribe-sync",
  "subscribe-sync": "subscribe-sync",
  cloud: "drive-mgmt",
  "drive-mgmt": "drive-mgmt",
  strm: "strm-gen",
  "strm-gen": "strm-gen",
  extra: "other",
  other: "other",
  system: "system",
})
const DEEP_LINK_PAGES = Object.freeze({
  basic: Object.freeze(["main"]),
  // 子页值不手抄：与 Config.vue 已在用的 segbar 定义（tabFields.js
  // 的 SUBSCRIBE_SYNC_SUBVIEWS、fields.js 的 TASK_SUBVIEWS）同一份，
  // 改一处即改两处；手抄会在此重复旧技术分组名的字面量
  //（test_config_nav_and_provider_names_follow_split 要求它们不得以
  // section value 形态出现在 Config.vue 里）。
  "subscribe-sync": Object.freeze(SUBSCRIBE_SYNC_SUBVIEWS.map((v) => v.value)),
  "drive-mgmt": Object.freeze(taskSubViewsFor("drive-mgmt").map((v) => v.value)),
  "strm-gen": Object.freeze(taskSubViewsFor("strm-gen").map((v) => v.value)),
  other: Object.freeze(taskSubViewsFor("other").map((v) => v.value)),
  system: Object.freeze(taskSubViewsFor("system").map((v) => v.value)),
})
// 原型 page 别名 → 子页值（search/download 是原型 TILES 的叫法）。
const DEEP_LINK_PAGE_ALIASES = Object.freeze({ search: "channels", download: "transfer" })
function resolveDeepLink(section, page) {
  const secRaw = String(section || "").trim().toLowerCase()
  const pageRaw = String(page || "").trim().toLowerCase()
  let sectionValue = DEEP_LINK_SECTIONS[secRaw] || ""
  let pageValue = DEEP_LINK_PAGE_ALIASES[pageRaw] || pageRaw
  // 只给 page 未给 section 时，按子页反推唯一所属分组。
  if (!sectionValue && pageValue) {
    for (const [sec, pages] of Object.entries(DEEP_LINK_PAGES)) {
      if (pages.includes(pageValue)) { sectionValue = sec; break }
    }
  }
  if (!sectionValue) return { section: "", page: "" }
  if (!pageValue || !DEEP_LINK_PAGES[sectionValue].includes(pageValue)) pageValue = ""
  return { section: sectionValue, page: pageValue }
}
function applyDeepLink(section, page) {
  const target = resolveDeepLink(section, page)
  if (!target.section) return false
  activeTab.value = target.section
  configSubView.value = target.page || firstSubViewFor(target.section)
  return true
}
const initialDeepLink = resolveDeepLink(props.initialSection, props.initialPage)
const activeTab = ref(initialDeepLink.section || "basic")

// 3.9.1：订阅同步下的子页切换（复刻原型）：订阅管理 / 榜单自动订阅 /
// 搜索渠道 / 下载转存；默认订阅管理（原型 section 的第一页）。
// 管理页与榜单页取订阅页签的分组切片（tabFields.js 的
// subscribeSyncSubSections；页签的订阅分组已按原型拆好）；
// 不再用设置弹窗自己的 subscribe-sync section（它把搜索/转存/
// 媒体组也混排进来，那就是 20:13 核对里“订阅列表混入搜索/转存/
// 媒体组”的来源）。
const configSubView = ref(initialDeepLink.page || firstSubViewFor(activeTab.value))
// 3.9.8：挂载方在弹窗已开着时改 initial-section/initial-page
//（如连续点不同格子），同样直达对应子页；v-if 重建时走上面初始值。
watch(
  () => [props.initialSection, props.initialPage],
  ([section, page]) => { applyDeepLink(section, page) },
)
// 3.9.2：4 页定义与工作台订阅页签共用 tabFields.js 的
// SUBSCRIBE_SYNC_SUBVIEWS，不再本地手抄（两处行为一致）。
const currentSubViews = computed(() => {
  // 3.9.7 P1-10：通用 segbar 列表。订阅同步沿用现成的
  // SUBSCRIBE_SYNC_SUBVIEWS（channels / transfer / manage / rank），
  // 其余分组走 fields.js 的 TASK_SUBVIEWS；单页分组（基础设置）只含
  // 一个 "main"，segbar 按原型规则不渲染。
  if (currentSection.value?.value === "subscribe-sync") return SUBSCRIBE_SYNC_SUBVIEWS
  return taskSubViewsFor(currentSection.value?.value)
})

const currentSubSection = computed(() => {
  // 3.9.7 P1-10：当前子页的 ConfigSection 切片；没有子页的分组
  // （common）返回 null，走模板的整组兜底分支；组件页（clean /
  // cache）的 taskSubSection 返回空分组壳，模板在它之前已按子页值
  // 挂了组件，不会走到这里。
  if (!currentSection.value) return null
  const views = taskSubViewsFor(currentSection.value.value)
  if (!views.length) return null
  return taskSubSection(currentSection.value, configSubView.value)
})

const subscribeSubSections = computed(() =>
  subscribeSyncSubSections(createTabSections(options, config)),
)
const subscribeSubSection = computed(() =>
  configSubView.value === "rank" ? subscribeSubSections.value.rank : subscribeSubSections.value.manage,
)
// 3.9.4：下载转存页后 3 组所在的页签（与工作台下载页同一份分组，
// 不另起定义）；传给 DownloadTransferPage，由它内层 ConfigSection 渲染。
const tabDownloadSection = computed(() =>
  createTabSections(options, config).find((s) => s.value === "download"),
)
function gotoTgMonitor() {
  // TG 频道列表由其他功能 → 频道监控分组维护。
  activeTab.value = "other"
  // 3.9.7 P1-10：其他功能已拆子页——频道监控子页值是 "channel"
  //（"channels" 是订阅同步的源渠道页，两者不同）。
  configSubView.value = "channel"
}

// 3.9.1：STRM 生成页分享清理卡片的 ref（ShareCleanupSection 的
// 立即扫描/立即执行清理经它调 ShareStrmCleaner 的 runScan/runExecute）。
const shareCleanerRef = ref(null)

// 3.8.1：Dock「智能体检」弹窗开关；「全量生成STRM」与首页 Dock 同款：
// POST /strm/full_scan（后台线程执行）。旧「全量同步」（sync/start）已
// 从 Dock 撤下——与首页 Dock「立即搜索」同一接口，入口在首页。
const doctorVisible = ref(false)
const fullStrmRunning = ref(false)
async function fullStrm() {
  if (fullStrmRunning.value) return
  fullStrmRunning.value = true
  try {
    const response = unwrapResponse(await api.post("plugin/CloudSubscribeX/strm/full_scan", {}))
    if (response.success === false) throw new Error(response.message || "全量生成STRM失败")
    notify(response.message || "全量生成STRM已开始")
  } catch (error) {
    notify(error?.message || String(error), "error")
  } finally {
    fullStrmRunning.value = false
  }
}

// 3.1.8 脏检查（原先没有 dirty 逻辑，顶栏徽标与“还原更改”都是新增）：
// 快照 = 打开时的配置 JSON，与当前 config 逐字比对。
const savedSnapshot = ref(JSON.stringify(JSON.parse(JSON.stringify(props.initialConfig || {}))))
const isDirty = computed(() => {
  try {
    return JSON.stringify(config) !== savedSnapshot.value
  } catch {
    return false
  }
})
function takeSnapshot() {
  try {
    savedSnapshot.value = JSON.stringify(config)
  } catch {}
}
/** 放弃未保存的修改，回到上次保存（或打开时）的状态。 */
function restoreConfig() {
  try {
    Object.assign(config, JSON.parse(savedSnapshot.value))
  } catch {}
}

// 3.9.13：脏守卫（115STRM pendingExitEvent 同款最小版）——此前 @close /
// @back-to-overview 两条退出路径都是直发 emit，未保存修改无声丢失
// （顶栏副标题“自动保护未保存变更”并无拦截实现）。只补退出确认，
// 不扩大范围：不脏直接退出；脏则弹确认，保存成功才退出，保存失败
// 留页（toast 已报保存失败），放弃则丢弃修改退出。
const pendingExitEvent = ref("close")
const unsavedDialog = ref(false)
function requestExit(event) {
  if (isDirty.value) {
    pendingExitEvent.value = event
    unsavedDialog.value = true
    return
  }
  emit(event)
}
function discardAndLeave() {
  unsavedDialog.value = false
  emit(pendingExitEvent.value)
}
async function saveAndLeave() {
  const ok = await save()
  if (!ok) return
  unsavedDialog.value = false
  emit(pendingExitEvent.value)
}

// 3.9.1：全局“显示高级设置”开关已删；高级收拢也已撤（fields.js
// 不再把组改名“高级 · 原标题”/默认折叠），字段按原名展开渲染；
// 常用设置取字段与搜索不受影响。

// 3.9.7 P1-10：切换分组时默认跳到该分组第一个子页（订阅同步沿用
// manage，基础设置是单页 "main"）。不重置会导致留在上一个分组
// 的子页值（如从其他功能/签到切到网盘整理时仍停留在 signin）。
function firstSubViewFor(sectionValue) {
  if (sectionValue === "subscribe-sync") return "manage"
  return taskSubViewsFor(sectionValue)[0]?.value || "manage"
}

function onNavClick(val, event) {
  activeTab.value = val;
  configSubView.value = firstSubViewFor(val);
  if (event?.currentTarget) {
    event.currentTarget.scrollIntoView({behavior: "smooth", inline: "center", block: "nearest"});
  }
}
// v1.29.5：6 个任务组与 ui_options scope 的映射；一个页签可能要多个
// scope（通知与签到同时要 notify 与 checkin）。
// 3.7.0：loadedOptionScopes 改为响应式 ref——计数徽标的就绪门控
//（sectionCountsReady）要跟着它变，否则徽标永远等不到加载完成。
const optionScopeByTab = Object.freeze({
  common: ["base"],
  // 3.9.7 P1-10/P1-13：基础设置也挂了 115 驱动字段（账号凭证复制），
  // 系统配置的驱动测试按钮同理，所以两页再加 "drive" scope，
  // 让驱动动态 options（scanProvider / account_key）能加载。
  basic: ["base", "drive"],
  "subscribe-sync": ["base", "subscriptions", "search"],
  "drive-mgmt": ["drive", "base"],
  "strm-gen": ["base"],
  other: ["notify", "checkin"],
  system: ["notify", "drive"],
})
const loadedOptionScopes = ref(new Set())
const optionScopeRequests = new Map()
const qrVisible = ref(false),
  qrProvider = ref("115"),
  directoryVisible = ref(false),
  directoryMode = ref("cloud"),
  directoryField = ref(""),
  directoryInitialPath = ref("/"),
  directoryProvider = ref("115"),
  saving = ref(false),
  refreshingAccounts = ref([]),
  testingSource = ref(""),
  testingAutoSubscribe = ref(""),
  autoSubscribeTestVisible = ref(false),
  autoSubscribeTestProvider = ref(""),
  autoSubscribeTestLoading = ref(false),
  autoSubscribeTestResult = ref(null),
  autoSubscribeTestError = ref(""),
  testingProxy = ref(false),
  testingAutoSubscribeProxy = ref(false),
  searchingTmdb = ref(false),
  tmdbSearched = ref(false),
  tmdbCandidates = ref([]),
  selectedTmdbId = ref(0),
  testResult = ref({}),
  selectedTestResourceType = ref(""),
  selectedTestFansub = ref(""),
  sourceTestVisible = ref(false),
  testSubmitted = ref(false),
  testError = ref(""),
  testElapsed = ref(null),
  previewVisible = ref(false),
  previewingUrl = ref(""),
  previewLoading = ref(false),
  previewError = ref(""),
  previewItems = ref([]),
  previewMeta = ref({}),
  previewBreadcrumbs = ref([]),
  previewResourceType = ref(""),
  previewShareUrl = ref(""),
  previewSource = ref(""),
  previewJuyingResourceId = ref(""),
  previewProviderData = ref({}),
  previewPendingResource = ref({}),
  previewTargetSeason = ref(null),
  previewTargetEpisodes = ref([]),
  unlockVisible = ref(false),
  unlockItem = ref(null),
  unlocking = ref(false),
  unlockError = ref(""),
  message = ref(""),
  messageType = ref("success"),
  messageVisible = ref(false)
let previewRequestId = 0
const options = reactive({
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
const baseSections = computed(() => createConfigSections(options, config))
const commonSection = computed(() => buildCommonSection(baseSections.value))
const allSections = computed(() => [commonSection.value, ...(baseSections.value || [])])
// 3.7.7：分组浏览视图不再做字段级过滤——高级字段已随所在组收进
// “高级 · 原标题”默认折叠组（fields.js），sections 即全部 section；
// 常用设置与搜索本来就不经过滤，不受影响。
const sections = allSections

// 侧栏计数：每 section 下已开启的开关数（type === "switch" 且当前值为真），
// 用已有配置数据实时计算；常用设置显示其 19 项里的已开数。
// #46：20→19（每日上传上限随 transfer.js 去重改到网盘驱动页动态 schema，不再进常用）。
// 3.9.8：计数徽标改原型 .nav-count（ConfigSidebar），不再用 Vuetify v-chip。
// 3.7.0：这里只算口径，不决定显示——显示由下面的 sectionCountsReady
// 门控（options 未加载完时不渲染徽标，而不是先给一个偏小的数）。
const sectionSwitchCounts = computed(() => {
  const counts = {}
  for (const section of sections.value || []) {
    let count = 0
    for (const group of section.groups || []) {
      for (const field of group.fields || []) {
        if (field?.type === "switch" && field?.key && config[field.key]) count += 1
      }
    }
    counts[section.value] = count
  }
  return counts
})

// 3.7.0：计数徽标就绪门控。动态字段（签到各渠道开关、搜索源开关、
// 驱动 schema 开关）要等后端 ui_options 按 scope 下发后才进 sections；
// 没加载完就按可见字段算，早期数字会偏小（3.5.1 曾出现 4→9，早期 4
// 是未加载完的状态）。所以每个分组的徽标只在它的全部 scope 都加载完
// 后才渲染，未就绪时不显示徽标。口径不变，仍是 sectionSwitchCounts。
const sectionCountsReady = computed(() => {
  const ready = {}
  for (const section of sections.value || []) {
    const scopes = optionScopeByTab[section.value] || ["base"]
    ready[section.value] = scopes.every((scope) => loadedOptionScopes.value.has(scope))
  }
  return ready
})

// 3.9.8：设置搜索改回原型下拉定位（§2.6）：索引 = 全部字段 label +
// 组标题 + 分组标题 + 动态项（15 搜索源名、网盘名）；按标题子串过滤，
// 最多 9 条；点按跳到对应分组/子页（ConfigSidebar 的 search-select）。
const searchQuery = ref("")
const searchIndex = computed(() => {
  const items = []
  const push = (title, category, section, subview) => {
    if (title) items.push({title: String(title), category, section, subview})
  }
  for (const section of baseSections.value || []) {
    for (const group of section.groups || []) {
      push(group.title, section.title, section.value)
      for (const field of group.fields || []) {
        push(field.label, section.title, section.value)
      }
    }
  }
  // 动态项：15 搜索源（订阅同步·搜索渠道）与网盘（订阅同步·下载转存）。
  for (const [value, name] of Object.entries(sourceNames.value || {})) {
    push(name, "搜索渠道", "subscribe-sync", "channels")
  }
  for (const drive of options.cloudDrives || []) {
    push(drive.name || drive.title || drive.value, "下载转存", "subscribe-sync", "transfer")
  }
  return items
})
const searchResults = computed(() => {
  const q = String(searchQuery.value || "").trim().toLowerCase()
  if (!q) return []
  return searchIndex.value.filter((item) => item.title.toLowerCase().includes(q)).slice(0, 9)
})
// 基础设置徽章口径是“开/关”（原型 badgeMode onoff）：取该组第一个开关的当前值。
const sectionFirstSwitch = computed(() => {
  const first = {}
  for (const section of sections.value || []) {
    const field = (section.groups || [])
      .flatMap((g) => g.fields || [])
      .find((f) => f?.type === "switch" && f?.key)
    first[section.value] = field ? Boolean(config[field.key]) : false
  }
  return first
})
function onSearchSelect(result) {
  if (!result?.section) return
  activeTab.value = result.section
  if (result.subview) configSubView.value = result.subview
  notify(`已定位到「${result.title}」所在分组`)
}

// ---------------------------------------------------------------- 常用设置
// v1.29.3：向导已删，取而代之的是常驻的“常用设置”section：
// 字段按 key 从既有 sections 里挑，不复制定义，避免两处漂移。
// v1.29.5：常用设置从 8 项扩到 20 项（分组表 GROUPING.md 开头所列）。
// 取字段时读 baseSections（全部 6 个任务 section，未按高级折叠过滤），
// 否则取不到 enable_cloud_upgrade（洗版设置，高级）。
// 3.8.0：漏斗已删，常用设置里的两处整理键是定时整理启用 + 执行间隔。
const COMMON_FIELD_KEYS = Object.freeze([
  "enabled",
  "cloud_drive",
  "cron",
  "platform_download_policy",
  "cross_transfer_enabled",
  "organize_schedule_enabled",
  "organize_schedule_interval_hours",
  "enable_cloud_upgrade",
  "tg_monitor_enabled",
  "strm_generate_enabled",
  "notify",
  "auto_subscribe_enabled",
  "media_server_refresh_enabled",
  "emby_proxy_enabled",
  "search_concurrency",
  "transfer_risk_cooldown",
  "upgrade_episode_limit",
  "checkin_auto_retry",
  "batch_size",
])

/** 从全部 section 里按 key 取字段定义（取不到就跳过，不报错） */
function pickFields(keys) {
  const wanted = new Set(keys)
  const picked = []
  for (const section of baseSections.value || []) {
    for (const group of section.groups || []) {
      for (const field of group.fields || []) {
        if (field?.key && wanted.has(field.key)) picked.push(field)
      }
    }
  }
  return picked
}

/** 按 key 分组拼出“常用设置”section：字段对象直接复用原定义 */
function buildCommonSection(list) {
  const byKey = new Map()
  for (const section of list || []) {
    for (const group of section.groups || []) {
      for (const field of group.fields || []) {
        if (field?.key) byKey.set(field.key, field)
      }
    }
  }
  const pick = (keys) => keys.map((key) => byKey.get(key)).filter(Boolean)
  const groups = []
  const baseFields = pick(["enabled", "cloud_drive", "cron", "platform_download_policy"])
  if (baseFields.length) {
    groups.push({title: "基础", icon: "mdi-cog-outline", fields: baseFields})
  }
  const transferFields = pick([
    "organize_schedule_enabled",
    "organize_schedule_interval_hours",
    "cross_transfer_enabled",
    "enable_cloud_upgrade",
    "upgrade_episode_limit",
    "transfer_risk_cooldown",
    "batch_size",
  ])
  if (transferFields.length) {
    groups.push({title: "转存与洗版", icon: "mdi-cloud-download-outline", fields: transferFields})
  }
  const playbackFields = pick([
    "tg_monitor_enabled",
    "strm_generate_enabled",
    "media_server_refresh_enabled",
    "emby_proxy_enabled",
  ])
  if (playbackFields.length) {
    groups.push({title: "监控与播放", icon: "mdi-file-video-outline", fields: playbackFields})
  }
  const subscribeFields = pick([
    "auto_subscribe_enabled",
    "notify",
    "search_concurrency",
    "checkin_auto_retry",
  ])
  if (subscribeFields.length) {
    groups.push({title: "订阅与通知", icon: "mdi-bell-outline", fields: subscribeFields})
  }
  return {
    value: "common",
    title: "常用设置",
    icon: "mdi-star-outline",
    groups,
  }
}

const navGroups = computed(() => {
  const all = sections.value || [];
  const map = new Map(all.map((s) => [s.value, s]));
  // 3.9.8：设置页左栏 6 个分组（复刻原型）：基础设置 / 订阅同步 /
  // 网盘管理 / STRM生成 / 其他功能 / 系统配置；“常用设置”组按原型删除
  //（buildCommonSection 仍保留，供可能恢复时用，不再进导航）。
  const groups = [
    {
      name: "基础设置",
      items: ["basic"].map((v) => map.get(v)).filter(Boolean),
    },
    {
      name: "订阅同步",
      items: ["subscribe-sync"].map((v) => map.get(v)).filter(Boolean),
    },
    {
      name: "网盘管理",
      items: ["drive-mgmt"].map((v) => map.get(v)).filter(Boolean),
    },
    {
      name: "STRM生成",
      items: ["strm-gen"].map((v) => map.get(v)).filter(Boolean),
    },
    {
      name: "其他功能",
      items: ["other"].map((v) => map.get(v)).filter(Boolean),
    },
    {
      name: "系统配置",
      items: ["system"].map((v) => map.get(v)).filter(Boolean),
    },
  ];
  return groups.filter((g) => g.items.length > 0);
});
// 移动端与 PC 端共用同一份顺序：先按分组次序展开，再平铺渲染，
// 避免两端出现「选项不同、顺序不同」的问题。
// 手机端导航（3.7.7 原型定版）：不再分分组行/子项行两行——每组恰好
// 一项，侧栏直接把 navGroups 平铺成单行横滑页签（ConfigSidebar）。
const currentSection = computed(() => {
  return sections.value.find((s) => s.value === activeTab.value) || sections.value[0];
});
const testResourceTypes = computed(() => {
  const declared = Array.isArray(testResult.value?.resource_types)
    ? testResult.value.resource_types
    : [];
  if (declared.length) return declared;
  const items = Array.isArray(testResult.value?.items) ? testResult.value.items : [];
  const counts = new Map();
  items.forEach((item) => {
    const value = String(item?.resource_type || "unknown").toLowerCase();
    const title = item?.resource_type_name || value;
    const current = counts.get(value) || {value, title, count: 0};
    current.count += 1;
    counts.set(value, current);
  });
  return [...counts.values()];
});
watch(testResourceTypes, (types) => {
  if (!types.some((item) => item.value === selectedTestResourceType.value)) {
    selectedTestResourceType.value = types[0]?.value || "";
  }
}, {immediate: true});
const testFansubs = computed(() => {
  const items = Array.isArray(testResult.value?.items) ? testResult.value.items : [];
  const counts = new Map();
  items.forEach((item) => {
    const fansub = String(item?.fansub || "").trim();
    if (fansub) {
      const current = counts.get(fansub) || {value: fansub, title: fansub, count: 0};
      current.count += 1;
      counts.set(fansub, current);
    }
  });
  return [...counts.values()].sort((a, b) => b.count - a.count);
});
watch(testFansubs, (fansubs) => {
  if (selectedTestFansub.value && !fansubs.some((item) => item.value === selectedTestFansub.value)) {
    selectedTestFansub.value = "";
  }
});
const filteredTestItems = computed(() => {
  const items = Array.isArray(testResult.value?.items) ? testResult.value.items : []
  let allItems = items;
  const merged = testResult.value?.merged_by_type;
  if (!allItems.length && merged && typeof merged === "object") {
    allItems = Object.entries(merged).flatMap(([resourceType, rows]) => {
      if (!Array.isArray(rows)) return [];
      return rows.map((row) => {
        const value = row && typeof row === "object" ? row : {};
        const title = String(value.title || value.note || "未命名资源");
        return {
          ...value,
          title,
          url: value.url || value.share_url || "",
          resource_type: value.resource_type || resourceType,
          resource_type_name: value.resource_type_name || value.resource_type || resourceType,
          size: value.size || value.size_human || 0,
          tags: Array.isArray(value.tags) ? value.tags : [],
        }
      })
    })
  }
  let result = allItems;
  if (selectedTestResourceType.value) {
    result = result.filter(
      (item) => String(item?.resource_type || "unknown").toLowerCase() === selectedTestResourceType.value,
    );
  }
  if (selectedTestFansub.value) {
    result = result.filter((item) => String(item?.fansub || "").trim() === selectedTestFansub.value);
  }
  return result;
})

const sourceNames = computed(() => {
  // 3.8.0：搜索渠道 subtabs 随 search 并入任务组“订阅同步”。
  const searchSec = allSections.value.find((s) => s.value === "subscribe-sync");
  const result = {}
  ;(searchSec?.subtabs || []).forEach((t) => {
    if (t.value && t.value !== "common") result[t.value] = t.title;
  });
  return result;
});

const autoSubscribeProviderNames = computed(() => {
  // 3.8.0：榜单源 subtabs 随“订阅源”并入任务组“订阅同步”。
  const subSec = allSections.value.find((s) => s.value === "subscribe-sync");
  const result = {}
  ;(subSec?.subtabs || []).forEach((t) => {
    if (t.value && t.value !== "global") result[t.value] = `${t.title}榜单`;
  });
  return result;
});

const autoSubscribeTestItems = computed(() => {
  const items = autoSubscribeTestResult.value?.data?.items || autoSubscribeTestResult.value?.items || [];
  return Array.isArray(items) ? items : [];
})
const autoSubscribeTestMessage = computed(() => {
  return autoSubscribeTestResult.value?.message || "测试完成";
})
const sourceTest = reactive({
  source: "",
  title: "",
  season: 1,
})

function unwrapResponse(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) {
    return raw.data
  }
  return raw || {}
}

function applyOptions(data) {
  Object.entries(data.defaults || {}).forEach(([key, value]) => {
    if (!(key in config)) config[key] = value
  })
  // 1.10.5：把后端默认值表留下来，供 ConfigSection 的“恢复默认值”
  // 与分组“有修改”圆点用（以前 options.defaults 从没赋值过，恢复时
  // 只能按类型猜默认值，文本框会被错恢复成空串）。
  if (data.defaults && typeof data.defaults === "object") {
    options.defaults = data.defaults
  }
  if ("sections" in data && Array.isArray(data.sections)) {
    options.sections = data.sections;
  }
  if ("subscribes" in data) {
    options.subscribes = Array.isArray(data.subscribes) ? data.subscribes : []
  }
  if ("mediaservers" in data) {
    options.mediaservers = Array.isArray(data.mediaservers) ? data.mediaservers : []
  }
  if ("media_library_webhook_urls" in data) {
    options.mediaLibraryWebhookUrls =
      data.media_library_webhook_urls && typeof data.media_library_webhook_urls === "object"
        ? data.media_library_webhook_urls
        : {}
  }
  if ("notification_types" in data) {
    options.notificationTypes = Array.isArray(data.notification_types) ? data.notification_types : []
  }
  if ("cloud_drives" in data) {
    options.cloudDrives = Array.isArray(data.cloud_drives) ? data.cloud_drives : []
  }
  if ("resource_types" in data) {
    options.resourceTypes = Array.isArray(data.resource_types) ? data.resource_types : [];
  }
  if ("sources" in data) {
    options.sources = Array.isArray(data.sources) ? data.sources : [];
  }
  if ("account" in data) {
    options.account = data.account && typeof data.account === "object" ? data.account : {}
  }
  if ("accounts" in data) {
    options.accounts = data.accounts && typeof data.accounts === "object" ? data.accounts : {}
  }
  if ("search_accounts" in data) {
    options.searchAccounts =
      data.search_accounts && typeof data.search_accounts === "object" ? data.search_accounts : {}
  }
  if ("pansou" in data) {
    options.pansou = data.pansou && typeof data.pansou === "object" ? data.pansou : {}
  }
  if ("driver_schemas" in data) {
    options.driverSchemas = Array.isArray(data.driver_schemas) ? data.driver_schemas : [];
    options.driverSchemas.forEach((schema) => {
      (schema.groups || []).forEach((group) => {
        (group.fields || []).forEach((field) => {
          if (field.key && field.default !== undefined && field.default !== null) {
            if (!(field.key in config) || config[field.key] === "" || config[field.key] === null || config[field.key] === undefined) {
              config[field.key] = field.default;
            }
          }
        });
      });
    });
  }
  if ("search_schemas" in data) {
    options.searchSchemas = Array.isArray(data.search_schemas) ? data.search_schemas : [];
    options.searchSchemas.forEach((schema) => {
      (schema.groups || []).forEach((group) => {
        (group.fields || []).forEach((field) => {
          if (field.key && field.default !== undefined && field.default !== null) {
            if (!(field.key in config) || config[field.key] === "" || config[field.key] === null || config[field.key] === undefined) {
              config[field.key] = field.default;
            }
          }
        });
      });
    });
  }
  if ("checkin_schemas" in data) {
    options.checkinSchemas =
      data.checkin_schemas && typeof data.checkin_schemas === "object"
        ? data.checkin_schemas
        : {providers: [], groups: []};
    (options.checkinSchemas.groups || []).forEach((group) => {
      (group.fields || []).forEach((field) => {
        if (field.key && field.default !== undefined && field.default !== null) {
          if (!(field.key in config) || config[field.key] === "" || config[field.key] === null || config[field.key] === undefined) {
            config[field.key] = field.default;
          }
        }
      });
    });
  }
}

// 3.9.10：原型 .toast 无内置定时——notify 里用 3500ms 定时器收起
//（与旧 v-snackbar timeout="3500" 同值）；messageType 仍保留在
// notify 签名里（调用方照旧传 success/warning/error），toast 本身
// 是原型单一样式，不按类型变色。
let messageTimer = null
function notify(text, type = "success") {
  message.value = text
  messageType.value = type
  messageVisible.value = true
  if (messageTimer) clearTimeout(messageTimer)
  messageTimer = setTimeout(() => {
    messageVisible.value = false
    messageTimer = null
  }, 3500)
}

async function testSearchProxy() {
  if (testingProxy.value) return
  const proxy = String(config.search_proxy || "").trim()
  if (!proxy) {
    notify("请先填写搜索渠道代理地址", "warning")
    return
  }
  testingProxy.value = true
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/search/proxy/test", {
        proxy,
        username: String(config.search_proxy_username || "").trim(),
        password: String(config.search_proxy_password || ""),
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
  const proxy = String(config.auto_subscribe_proxy || "").trim();
  if (!proxy) {
    notify("请先填写榜单代理地址", "warning");
    return;
  }
  testingAutoSubscribeProxy.value = true;
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/auto_subscribe/proxy/test", {
        proxy,
        username: String(config.auto_subscribe_proxy_username || "").trim(),
        password: String(config.auto_subscribe_proxy_password || ""),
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

async function requestResourceUrl(item) {
  const response = unwrapResponse(
    await api.post("plugin/CloudSubscribeX/search/unlock", {
      source: item.source || sourceTest.source,
      item,
      config: sourceTestConfig(item.source || sourceTest.source),
    }),
  )
  if (response.success === false) throw new Error(response.message || "资源链接获取失败")
  const data = response.data?.data || response.data || {}
  if (!data.url) throw new Error(response.message || "资源链接获取失败")
  applySearchAccountPoints(item.source, data.deducted_points);
  item.url = data.url
  item.need_access = false
  item.need_unlock = false
  item.is_unlocked = true
  return response.message || "资源链接已获取"
}

function applySearchAccountPoints(source, deductedPoints) {
  const normalizedSource = String(source || "")
    .trim()
    .toLowerCase();
  const points = Number(deductedPoints);
  if (!normalizedSource || !Number.isFinite(points) || points <= 0) return;
  const account = options.searchAccounts?.[normalizedSource];
  const available = Number(account?.points?.available);
  if (!account || !Number.isFinite(available)) return;
  options.searchAccounts = {
    ...options.searchAccounts,
    [normalizedSource]: {
      ...account,
      points: {
        ...(account.points || {}),
        available: Math.max(0, available - points),
      },
    },
  }
}

const previewHdhiveResourceRef = ref("");
const previewHdhiveUnlocked = ref(false);

async function previewResource(item) {
  if (!canPreviewResource(item)) return
  if (previewingUrl.value) return;
  const requestId = ++previewRequestId
  previewingUrl.value = previewResourceKey(item)
  const shareUrl = String(item.url || "")
  previewVisible.value = true
  previewLoading.value = false
  previewError.value = ""
  previewItems.value = []
  previewResourceType.value = String(item.resource_type || "").toLowerCase()
  previewShareUrl.value = shareUrl
  previewSource.value = String(item.source || "").toLowerCase()
  previewJuyingResourceId.value = String(item.provider_data?.resource_id || "");
  previewHdhiveResourceRef.value = String(item.resource_ref || "");
  previewProviderData.value = {...(item.provider_data || {})};
  previewPendingResource.value = {
    pending_resolution: Boolean(item.pending_resolution),
    provider_data: {...(item.provider_data || {})},
    // HDHaven 降级展示所需的元数据
    episode_range: String(item.episode_range || item.remark || ""),
    unlock_points: Number(item.unlock_points || 0),
  }
  previewHdhiveUnlocked.value = Boolean(item.is_unlocked)
  previewTargetSeason.value = item.target_season ?? null
  previewTargetEpisodes.value = Array.isArray(item.target_episodes) ? [...item.target_episodes] : []
  previewMeta.value = {
    provider_name: "",
    resource_type_name: String(item.resource_type_name || item.resource_type || ""),
    share_url: previewShareUrl.value,
  }
  const breadcrumbs = [{ id: "", name: "根目录" }]
  previewBreadcrumbs.value = breadcrumbs
  await loadPreviewDirectory("", breadcrumbs, requestId)
  if (requestId === previewRequestId && previewShareUrl.value) {
    item.url = previewShareUrl.value
    item.need_access = false
    item.need_unlock = false
    item.is_unlocked = true
    item.pending_resolution = false
  }
  if (requestId === previewRequestId) previewingUrl.value = ""
}

async function loadPreviewDirectory(parentId, breadcrumbs, requestId = ++previewRequestId) {
  const isPending =
    !previewShareUrl.value &&
    (Boolean(previewJuyingResourceId.value) ||
      Boolean(previewHdhiveResourceRef.value) ||
      Boolean(previewPendingResource.value.pending_resolution));
  if (!previewShareUrl.value && !isPending) return;
  const resourceType = previewResourceType.value
  const shareUrl = previewShareUrl.value
  previewLoading.value = true
  previewError.value = ""
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/search/preview", {
        resource_type: resourceType,
        url: shareUrl,
        parent_id: parentId || "",
        source: previewSource.value,
        resource_ref: previewHdhiveResourceRef.value,
        provider_data: previewProviderData.value,
        is_unlocked: previewHdhiveUnlocked.value,
        target_season: previewTargetSeason.value,
        target_episodes: previewTargetEpisodes.value,
        ...previewPendingResource.value,
        episode_range: previewPendingResource.value.episode_range || "",
        unlock_points: previewPendingResource.value.unlock_points || 0,
        config: isPending ? sourceTestConfig(previewSource.value) : undefined,
      }),
    )
    if (requestId !== previewRequestId || !previewVisible.value) return
    if (response.success === false) throw new Error(response.message || "资源预览失败")
    const data = response.data?.data || response.data || {}
    if (data.resource_type) {
      previewResourceType.value = String(data.resource_type).toLowerCase()
    }
    if (data.share_url) {
      previewShareUrl.value = String(data.share_url)
      previewPendingResource.value.pending_resolution = false
    }
    previewItems.value = Array.isArray(data.items) ? data.items : []
    previewMeta.value = {
      provider_name: String(data.provider_name || ""),
      resource_type_name: String(data.resource_type_name || ""),
      display_name: String(data.display_name || ""),
      info_hash: String(data.info_hash || ""),
      size: Number(data.size || 0),
      share_url: String(data.share_url || shareUrl),
    }
    previewBreadcrumbs.value = breadcrumbs
  } catch (error) {
    if (requestId !== previewRequestId || !previewVisible.value) return
    previewItems.value = []
    previewError.value = error?.response?.data?.message || error.message || String(error)
  } finally {
    if (requestId === previewRequestId) previewLoading.value = false
  }
}

function openPreviewFolder(file) {
  if (!file?.can_enter || previewLoading.value) return
  loadPreviewDirectory(String(file.id || ""), [
    ...previewBreadcrumbs.value,
    { id: String(file.id || ""), name: String(file.name || "未命名目录") },
  ])
}

function openPreviewBreadcrumb(index) {
  const breadcrumb = previewBreadcrumbs.value[index]
  if (!breadcrumb || previewLoading.value) return
  loadPreviewDirectory(String(breadcrumb.id || ""), previewBreadcrumbs.value.slice(0, index + 1))
}

function confirmUnlock(item) {
  unlockItem.value = item || null
  unlockError.value = ""
  unlockVisible.value = Boolean(item)
}

async function unlockResource() {
  const item = unlockItem.value
  if (!item || unlocking.value) return
  unlocking.value = true
  unlockError.value = ""
  let shouldPreview = false
  try {
    const message = await requestResourceUrl(item)
    unlockVisible.value = false
    shouldPreview = canPreviewResource(item)
    notify(shouldPreview ? `${message}，正在打开预览` : `${message}，现在可以复制`)
  } catch (error) {
    unlockError.value = error?.response?.data?.message || error.message || String(error)
  } finally {
    unlocking.value = false
  }
  if (shouldPreview) await previewResource(item)
}

function sourceTestConfig(source) {
  return JSON.parse(JSON.stringify(config));
}

function openQrCode(provider) {
  qrProvider.value = String(provider || "115")
  qrVisible.value = true
}

async function handleQrSuccess(payload) {
  const provider = String(payload?.provider || qrProvider.value || "")
    .trim()
    .toLowerCase()
  const credentials = payload?.credentials
  if (credentials && typeof credentials === "object") {
    Object.assign(config, credentials)
  }
  try {
    if (provider) {
      await refreshAccount(`drive:${provider}`, { silent: true })
    }
  } catch (error) {
    notify(`账号信息刷新失败：${error.message || error}`, "warning")
  }
}

function openDirectoryPicker(fieldKey, provider, isLocal = false, defaultPath = "/") {
  directoryField.value = fieldKey
  directoryMode.value = isLocal ? "local" : "cloud";
  directoryProvider.value = String(provider || config.cloud_drive || "115")
  directoryInitialPath.value = String(config[fieldKey] || defaultPath || "/").trim() || "/"
  directoryVisible.value = true
}

function selectDirectory(path) {
  if (directoryField.value) config[directoryField.value] = path || "/"
  directoryVisible.value = false
}

function optionScopesForTab(tab = activeTab.value) {
  return optionScopeByTab[String(tab || "tracking")] || ["base"]
}

async function loadOptions(scope = "base", {force = false, refresh = false} = {}) {
  const normalizedScope = String(scope || "base")
    .trim()
    .toLowerCase()
  if (!force && loadedOptionScopes.value.has(normalizedScope)) return
  if (optionScopeRequests.has(normalizedScope)) {
    return optionScopeRequests.get(normalizedScope)
  }
  const request = (async () => {
    if (normalizedScope === "base") options.rsshubLoading = true;
    const query = new URLSearchParams({ scope: normalizedScope })
    if (refresh) query.set("refresh", "true");
    const response = unwrapResponse(await api.get(`plugin/CloudSubscribeX/ui_options?${query}`))
    if (response.success === false) {
      throw new Error(response.message || "加载配置选项失败")
    }
    applyOptions(response.data?.data || response.data || response)
    loadedOptionScopes.value.add(normalizedScope)
    if (normalizedScope === "base") options.rsshubLoading = false;
  })()
  optionScopeRequests.set(normalizedScope, request)
  try {
    return await request
  } finally {
    if (normalizedScope === "base") options.rsshubLoading = false;
    optionScopeRequests.delete(normalizedScope)
  }
}

async function loadDynamicOptions(descriptor, {refresh = false} = {}) {
  const scope = String(descriptor?.scope || "").trim().toLowerCase();
  if (!scope) return;
  options.dynamicOptionLoading[scope] = true;
  options.dynamicOptionErrors[scope] = "";
  try {
    await loadOptions(scope, {force: refresh, refresh});
  } catch (error) {
    const message = error?.response?.data?.message || error.message || String(error);
    options.dynamicOptionErrors[scope] = `加载失败：${message}`;
  } finally {
    options.dynamicOptionLoading[scope] = false;
  }
}

function refreshDynamicOptions(descriptor) {
  return loadDynamicOptions(descriptor, {refresh: true});
}

async function reloadVisibleOptionScopes() {
  loadedOptionScopes.value.clear()
  const scopes = [...new Set(["base", ...optionScopesForTab()])];
  await Promise.all(scopes.map((scope) => loadOptions(scope, { force: true })))
}

async function refreshAccount(accountKey, { silent = false } = {}) {
  const normalizedKey = String(accountKey || "")
    .trim()
    .toLowerCase()
  if (!normalizedKey || refreshingAccounts.value.includes(normalizedKey)) return
  refreshingAccounts.value = [...refreshingAccounts.value, normalizedKey]
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/account/refresh", {
        key: normalizedKey,
      }),
    )
    if (response.success === false) {
      throw new Error(response.message || "账户信息刷新失败")
    }
    const data = response.data?.data || response.data || {}
    const [category, source] = String(data.key || normalizedKey).split(":", 2)
    const account = data.account && typeof data.account === "object" ? data.account : {}
    if (category === "drive") {
      options.accounts = { ...options.accounts, [source]: account }
      if (String(config.cloud_drive || "") === source) {
        options.account = account
      }
    } else if (category === "search") {
      options.searchAccounts = { ...options.searchAccounts, [source]: account }
    }
    if (!silent) {
      notify(
        response.message || (data.limited ? "刷新过于频繁，已显示最近一次账户信息" : "账户信息已刷新"),
        data.limited ? "warning" : "success",
      )
    }
  } catch (error) {
    if (!silent) {
      notify(`账户信息刷新失败：${error.message || error}`, "error")
    }
  } finally {
    refreshingAccounts.value = refreshingAccounts.value.filter((key) => key !== normalizedKey)
  }
}

async function save() {
  if (saving.value) return false
  saving.value = true
  messageVisible.value = false
  try {
    const payload = JSON.parse(JSON.stringify(config))
    delete payload.hdhive_oauth_callback
    const response = unwrapResponse(await api.post("plugin/CloudSubscribeX/config/save", payload))
    if (response.success === false) {
      throw new Error(response.message || "保存配置失败")
    }
    const savedConfig = response.data?.data || response.data
    if (savedConfig && typeof savedConfig === "object") {
      Object.assign(config, JSON.parse(JSON.stringify(savedConfig)))
    }
    // 3.1.8：保存成功后刷新脏检查快照，顶栏徽标回到“已同步”。
    takeSnapshot()
    await reloadVisibleOptionScopes()
    notify(response.message || "配置已保存")
    return true
  } catch (e) {
    notify(`保存配置失败：${e.message || e}`, "error")
    return false
  } finally {
    saving.value = false
  }
}

async function handleCheckinResult(result) {
  const providerName = result?.providerName || "签到服务"
  if (result?.success && result?.providerKey) {
    const key = result.providerKey;
    if (options.searchAccounts?.[key] && result.points_after !== undefined) {
      const current = options.searchAccounts[key];
      current.points = {
        ...(current.points || {}),
        available: result.points_after,
      };
    }
  }
  notify(
    result?.message || (result?.success ? `${providerName} 签到完成` : `${providerName} 签到失败`),
    result?.success ? "success" : "error",
  )
}

let hdhiveOauthWindow = null;
const hdhiveOauthAction = ref("");

function hdhiveOAuthPayload() {
  return {
    client_id: String(config.hdhive_client_id || "").trim(),
    app_secret: String(config.hdhive_api_key || "").trim(),
    redirect_uri: String(config.hdhive_redirect_uri || "").trim(),
    response_mode: String(config.hdhive_response_mode || "redirect").trim(),
    scope: "query unlock write",
  }
}

async function startHdhiveOAuth() {
  if (hdhiveOauthAction.value) return
  const oauthPopup = window.open("about:blank", "hdhive-openapi-oauth", "width=560,height=760,noopener=no")
  hdhiveOauthAction.value = "start"
  try {
    const response = unwrapResponse(await api.post("plugin/CloudSubscribeX/hdhive/oauth/start", hdhiveOAuthPayload()))
    if (response.success === false) {
      throw new Error(response.message || "生成 HDHive 授权链接失败")
    }
    const data = response.data?.data || response.data || {}
    if (!data.authorize_url) throw new Error("HDHive 授权链接为空")
    if (oauthPopup) {
      oauthPopup.location.href = data.authorize_url
      hdhiveOauthWindow = oauthPopup
    } else {
      window.open(data.authorize_url, "_blank", "noopener,noreferrer")
    }
    notify(response.message || "HDHive 授权页已打开")
  } catch (error) {
    if (oauthPopup && !oauthPopup.closed) oauthPopup.close()
    notify(`发起 HDHive 授权失败：${error.message || error}`, "error")
  } finally {
    hdhiveOauthAction.value = ""
  }
}

async function exchangeHdhiveOAuth(callbackData = {}) {
  if (hdhiveOauthAction.value) return
  hdhiveOauthAction.value = "exchange"
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/hdhive/oauth/exchange", {
        ...hdhiveOAuthPayload(),
        callback: String(config.hdhive_oauth_callback || "").trim(),
        code: String(callbackData.code || "").trim(),
        state: String(callbackData.state || "").trim(),
      }),
    )
    if (response.success === false) {
      throw new Error(response.message || "HDHive 用户授权失败")
    }
    const data = response.data?.data || response.data || {}
    config.hdhive_access_token = data.access_token || ""
    config.hdhive_refresh_token = data.refresh_token || ""
    config.hdhive_token_expires_at = Number(data.token_expires_at || 0)
    config.hdhive_auth_code = ""
    config.hdhive_oauth_callback = ""
    if (hdhiveOauthWindow && !hdhiveOauthWindow.closed) hdhiveOauthWindow.close()
    hdhiveOauthWindow = null
    notify(data.warning || "HDHive OpenAPI 授权成功，请保存配置使 Token 生效", data.warning ? "warning" : "success")
  } catch (error) {
    notify(`完成 HDHive 授权失败：${error.message || error}`, "error")
  } finally {
    hdhiveOauthAction.value = ""
  }
}

function handleHdhiveOAuthMessage(event) {
  if (event.origin !== "https://re0.me") return;
  const payload = event.data
  if (
    !payload ||
    payload.source !== "hdhive-openapi" ||
    payload.type !== "authorization_response" ||
    String(payload.client_id || "") !== String(config.hdhive_client_id || "")
  )
    return
  exchangeHdhiveOAuth(payload)
}

function openSourceTest(source) {
  if (testingSource.value || !sourceNames.value[source]) return;
  sourceTest.source = source
  tmdbCandidates.value = []
  tmdbSearched.value = false
  selectedTmdbId.value = 0
  testResult.value = {}
  selectedTestResourceType.value = "";
  selectedTestFansub.value = "";
  testSubmitted.value = false
  testError.value = ""
  testElapsed.value = null
  sourceTestVisible.value = true
}

async function searchTmdbCandidates() {
  if (searchingTmdb.value || testingSource.value) return
  const title = String(sourceTest.title || "").trim()
  if (!title) {
    testError.value = "请输入媒体名称"
    return
  }
  searchingTmdb.value = true
  tmdbSearched.value = false
  tmdbCandidates.value = []
  selectedTmdbId.value = 0
  testResult.value = {}
  selectedTestResourceType.value = "";
  selectedTestFansub.value = "";
  testSubmitted.value = false
  testError.value = ""
  try {
    const response = unwrapResponse(await api.post("plugin/CloudSubscribeX/search/tmdb", { title }))
    if (response.success === false) {
      throw new Error(response.message || "TMDB 查询失败")
    }
    const data = response.data?.data || response.data || {}
    tmdbCandidates.value = Array.isArray(data.items) ? data.items : []
    tmdbSearched.value = true
  } catch (e) {
    testError.value = e?.response?.data?.message || e.message || String(e)
  } finally {
    searchingTmdb.value = false
  }
}

async function testSource(candidate) {
  if (testingSource.value || !candidate?.tmdb_id) return
  testingSource.value = sourceTest.source
  selectedTmdbId.value = Number(candidate.tmdb_id || 0)
  testError.value = ""
  testElapsed.value = null
  testSubmitted.value = false
  messageVisible.value = false
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/search/test", {
        source: sourceTest.source,
        title: candidate.title,
        original_title: candidate.original_title || "",
        year: candidate.year || null,
        tmdb_id: candidate.tmdb_id,
        imdb_id: candidate.imdb_id || null,
        tvdb_id: candidate.tvdb_id || null,
        douban_id: candidate.douban_id || null,
        bangumi_id: candidate.bangumi_id || null,
        anilist_id: candidate.anilist_id || null,
        media_type: candidate.media_type,
        season: candidate.media_type === "tv" ? sourceTest.season : null,
        config: sourceTestConfig(sourceTest.source),
      }),
    )
    if (response.success === false) {
      testElapsed.value = response.data?.elapsed_seconds ?? null
      throw new Error(response.message || "搜索渠道测试失败")
    }
    testResult.value = response.data?.data || response.data || {}
    testElapsed.value = testResult.value.elapsed_seconds ?? null
    testSubmitted.value = true
    notify(response.message || "搜索渠道测试完成")
  } catch (e) {
    const status = Number(e?.response?.status || 0)
    const errorData = e?.response?.data?.data || e?.response?.data || {}
    testElapsed.value = errorData.elapsed_seconds ?? testElapsed.value
    testError.value =
      status === 502
        ? `${sourceNames.value[sourceTest.source] || "搜索渠道"} 测试请求被网关中断（HTTP 502），请检查渠道服务状态及反向代理超时`
        : e?.response?.data?.message || e.message || String(e)
  } finally {
    testingSource.value = ""
    selectedTmdbId.value = 0
  }
}

async function testAutoSubscribe(provider) {
  if (testingAutoSubscribe.value) return;
  testingAutoSubscribe.value = provider;
  autoSubscribeTestProvider.value = provider;
  autoSubscribeTestVisible.value = true;
  autoSubscribeTestLoading.value = true;
  autoSubscribeTestResult.value = null;
  autoSubscribeTestError.value = "";
  try {
    const response = unwrapResponse(
      await api.post("plugin/CloudSubscribeX/auto_subscribe/test", {
        provider_id: provider,
        config: JSON.parse(JSON.stringify(config)),
      }),
    )
    autoSubscribeTestResult.value = response;
    if (response.success === false) autoSubscribeTestError.value = response.message || "榜单测试失败";
  } catch (error) {
    autoSubscribeTestError.value = error?.response?.data?.message || error.message || String(error);
  } finally {
    autoSubscribeTestLoading.value = false;
    testingAutoSubscribe.value = "";
  }
}

const sidebarRef = ref(null)
const stageScrollRef = ref(null)
// 3.9.12：切页/切子页后回顶——滚动体是内层 .stage-scroll（115STRM
// 同款：主页签 watch 调滚动体 scrollTo({top:0, behavior:'smooth'})）。
// 3.9.11 的做法是错的：它复位宿主弹窗内容盒 .v-overlay__content，
// 但那条链只在自有 v-dialog 全屏时成立，宿主齿轮直挂 ./Config 时
// 根本没有 overlay 内容盒；且 3.9.10/3.9.11“让文档成为唯一滚动体”
// 的方向已被推翻——滚动从不靠文档/overlay，只靠内层 .stage-scroll，
// 两条挂载链下它是同一个元素。nextTick 仍保留（3.9.11 已补）。
watch([activeTab, configSubView], () => {
  nextTick(() => {
    stageScrollRef.value?.scrollTo({top: 0, behavior: "smooth"})
  })
})
// 3.1.8 快捷键：⌘S / Ctrl+S 保存（与底部 Dock 按钮同效），⌘K / Ctrl+K
// 聚焦设置搜索。只在设置页挂载期间生效。
// 3.7.5：搜索框已移到左侧边栏顶部，⌘K 聚焦侧栏搜索框。
function handleConfigShortcuts(event) {
  if (!event || !(event.metaKey || event.ctrlKey)) return
  const key = String(event.key || "").toLowerCase()
  if (key === "s") {
    event.preventDefault()
    void save()
  } else if (key === "k") {
    event.preventDefault()
    try {
      sidebarRef.value?.focusSearch?.()
    } catch {}
  }
}

onMounted(async () => {
  window.addEventListener("message", handleHdhiveOAuthMessage)
  window.addEventListener("keydown", handleConfigShortcuts)
  // 3.9.13：页模式下 Config 不再是弹窗，宿主不需要按 62rem 定宽布
  // 局——layout 上报只在齿轮链（!pageMode）发，页模式不发。
  if (!props.pageMode) emit("layout", { maxWidth: "62rem" })
  try {
    await Promise.all([loadOptions("base"), loadOptions("search")]);
  } catch (e) {
    notify(`加载配置选项失败：${e.message || e}`, "warning")
  }
  // 3.7.0：计数徽标要等各分组 scope 加载完才显示；除 base/search 外
  // 的 scope（subscriptions/notify/checkin/drive）平时只在切页签时
  // 懒加载，这里空闲时后台预拉一次，让各分组计数尽早齐全。失败静默
  // 吞掉，切页签时仍会按原逻辑重试并提示，不多弹警告。
  const preloadRemainingScopes = () => {
    const remaining = ["subscriptions", "notify", "checkin", "drive"].filter(
      (scope) => !loadedOptionScopes.value.has(scope),
    )
    if (!remaining.length) return
    void Promise.allSettled(remaining.map((scope) => loadOptions(scope)))
  }
  if (typeof window !== "undefined" && typeof window.requestIdleCallback === "function") {
    window.requestIdleCallback(preloadRemainingScopes, {timeout: 3000})
  } else {
    setTimeout(preloadRemainingScopes, 800)
  }
})

watch(activeTab, (tab) => {
  Promise.all(
    optionScopesForTab(tab).map((scope) =>
      loadOptions(scope).catch((error) => {
        notify(`加载配置选项失败：${error.message || error}`, "warning")
      }),
    ),
  )
})

onBeforeUnmount(() => {
  previewRequestId += 1
  if (messageTimer) clearTimeout(messageTimer)
  window.removeEventListener("message", handleHdhiveOAuthMessage)
  window.removeEventListener("keydown", handleConfigShortcuts)
  if (hdhiveOauthWindow && !hdhiveOauthWindow.closed) hdhiveOauthWindow.close()
})

watch(previewVisible, (visible) => {
  if (visible) return
  previewRequestId += 1
  previewingUrl.value = ""
  previewLoading.value = false
  previewError.value = ""
  previewItems.value = []
  previewMeta.value = {}
  previewBreadcrumbs.value = []
  previewResourceType.value = ""
  previewShareUrl.value = ""
  previewSource.value = ""
  previewJuyingResourceId.value = ""
  previewHdhiveResourceRef.value = "";
  previewHdhiveUnlocked.value = false
  previewProviderData.value = {};
  previewPendingResource.value = {};
  previewTargetSeason.value = null
  previewTargetEpisodes.value = []
})

// 3.9.8：normalizeAutoSubscribeYears 原先只被调用、从未定义——外部重设
// initialConfig 时 watcher 会抛 ReferenceError。这里补最小实现：只把
// 榜单年份键的字符串数字转成数字，其余值原样不动（不改任何默认值）。
function normalizeAutoSubscribeYears(cfg) {
  if (!cfg || typeof cfg !== "object") return
  for (const key of Object.keys(cfg)) {
    if (!/_min_year$/.test(key) && !/_year$/.test(key)) continue
    const value = cfg[key]
    if (typeof value === "string" && value.trim() !== "" && Number.isFinite(Number(value))) {
      cfg[key] = Number(value)
    }
  }
}

watch(
  () => props.initialConfig,
  (value) => {
    Object.assign(config, JSON.parse(JSON.stringify(value || {})));
    normalizeAutoSubscribeYears(config);
    // 3.1.8：外部重设配置后刷新脏检查快照。
    takeSnapshot();
  },
  { deep: true },
)

</script>

<style scoped>
/* 3.9.8：设置页壳按复刻原型重做——顶栏 .topbar、左栏 .sidebar、切换条
   .segbar、内容区 .stage/.stage-scroll、底部 .dock、按钮 .btn、徽章 .badge
   全部由 csx-prototype.css 给；这里只留弹窗宿主尺寸、玻璃壳与布局骨架，
   以及 ≤959px 恢复内层滚动的规则（3.9.5 移动端修复，不动）。 */
.cloud-subscribe-config {
  display: flex;
  width: min(62rem, calc(100vw - 32px));
  max-width: min(62rem, 100%);
  min-width: 0;
  height: min(800px, calc(100dvh - 56px));
  max-height: min(800px, calc(100dvh - 56px));
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
}

/* 3.9.12：:global(.v-overlay__content:has(...)) 两条规则已删——联邦
   PostCSS（vite.config.js 的 vuetify-filter）会把裸 .v- 选择器整条
   剥掉，它们进不了 dist，是死代码；且新滚动架构不再依赖 overlay
   内容盒（见文件末尾 ≤960px 块）。 */
/* 顶栏 / segbar / Dock 是 .config-main 纵向 flex 的固定行，不得被
   滚动内容压缩（115STRM 同款：顶栏与 Dock 均为 flex-shrink:0）。 */
.config-main-header,
.config-main .segbar,
.config-main .dock {
  flex-shrink: 0;
}

/* 窗口壳：原型 .window 的玻璃底 + blur(22px) saturate(170%) + 22px 圆角 +
   hair 描边 + 窗口阴影（token 走 .csx-scope，根节点已挂）。 */
.config-shell {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  height: 100%;
  max-height: 100%;
  min-height: 0;
  flex: 1 1 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-radius: 22px;
  border: 1px solid var(--hair);
  background: var(--glass);
  -webkit-backdrop-filter: blur(22px) saturate(170%);
  backdrop-filter: blur(22px) saturate(170%);
  box-shadow: 0 24px 60px -24px rgba(3, 105, 161, 0.35), 0 2px 8px rgba(15, 23, 42, 0.08);
}

.config-layout {
  display: flex;
  flex-direction: row;
  width: 100%;
  height: 100%;
  min-height: 0;
  flex: 1 1 auto;
  overflow: hidden;
}

/* 右侧主区域：顶栏 + segbar + 内容区 + Dock 纵向排布。 */
.config-main {
  flex: 1 1 0;
  min-width: 0 !important;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* 3.9.12：.stage（.config-main-body）必须 min-height:0——它是
   .config-main 纵向 flex 的 flex:1 项；min-height:auto 时自动最小
   尺寸取内容高度（.stage-scroll 内全部字段高），主区顶出根节点、
   Dock 被推出视口（桌面 1440×900 实测 stage 919px > 根 800px、
   Dock 底边 1101px）。任务书第 1 项点名的各级容器之一。
   移动端网格行已是 minmax(0,1fr)，本规则补桌面 flex 链。 */
.config-main-body {
  min-height: 0;
}

@media (max-width: 768px) {
  /* Config 已由 AppPageDashboard 以 v-else 直接挂在页面根下，不在
     .v-overlay__content 内；因此旧的 :has(.cloud-subscribe-config)
     dialog 选择器不会命中。 */
  .cloud-subscribe-config {
    width: 100%;
    max-width: 100%;
  }
  .config-shell {
    border-radius: 0;
    border: none;
  }
}

/* 3.9.12：3.9.5 的 ≤959px 块已删——它把 .config-section-scroll 恢复成
   第二滚动体（overflow-y:auto），与“唯一滚动体是 .stage-scroll”
   冲突；.config-tab-content / .config-section-scroll 的 overflow 现由
   ConfigSection.vue 自己的基规则给 overflow:visible，不再分档。 */

/* 3.9.12：滚动架构按 115STRM 重做（替换 3.9.9 纵向块与 3.9.11 释放块，
   两块整段删除，不再留“解除定高、靠文档/overlay 滚动”的死路）。
   115STRM 的架构：滚动体是内层容器 .p115-config-stage（min-height:0
   + overflow-y:auto + overscroll-behavior:contain +
   -webkit-overflow-scrolling:touch），外框定高，顶栏/底部 Dock 均为
   flex-shrink:0；文档本来就是 overflow:hidden 锁死的，滚动从不靠文档。
   对应到 CSX：
   (1) 根节点仍是定高窗口（桌面 min(800px, 100dvh-56px) 不动；手机
       ≤960px 用 92dvh——与 115STRM 的 ≤768px 92dvh 对齐，取并集）；
   (2) 唯一滚动体是现有的 .stage-scroll（原型已给 flex:1 +
       overflow-y:auto + min-height:0；这里只补 overscroll-behavior /
       -webkit-overflow-scrolling / overflow-x:hidden，不再复写高度）；
   (3) 其余各级容器只做 min-height:0 + overflow:visible，不得再设
       overflow-y:auto 或定高——.config-shell/.config-layout/
       .config-main/.stage/.config-tab-content/.config-section-scroll
       的释放由各自基规则与 ConfigSection.vue 承担，本块不再逐层放开；
   (4) 移动端 DOM 顺序重排：顶栏 → 侧栏（搜索框 → 主页签）→ segbar
       → 内容滚动体 → Dock。用网格区域重排：.config-main 改
       display:contents，让其子项直接参与父网格；桌面端 DOM 与两列
       布局一行不动（本块只在 ≤960px 生效）。
   (5) 两条挂载链下都成立：CSX 自有 v-dialog（:fullscreen）与宿主
       齿轮直挂 ./Config——滚动只依赖 Config 自己的定高根节点与内层
       .stage-scroll，不依赖 .v-overlay__content 的 overflow。
   (6) 顶栏副标题窄屏隐藏（3.9.5 旧规则原地保留，仍在 ≤960px 生效）。 */
@media (max-width: 960px) {
  .cloud-subscribe-config {
    width: 100%;
    height: 100dvh;
    min-height: 100dvh;
    max-width: 100%;
    max-height: 100dvh;
  }
  .config-shell {
    border-radius: 0;
    border: none;
  }
  .config-layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    /* 移动端固定为标题、搜索/分类、子页签、内容、底部操作的顺序。 */
    grid-template-rows: auto auto auto minmax(0, 1fr) auto;
    grid-template-areas:
      "topbar"
      "sidebar"
      "segbar"
      "stage"
      "dock";
  }
  .config-main {
    display: contents;
  }
  .config-main-header {
    grid-area: topbar;
    position: relative;
    z-index: 5;
  }
  .config-main-header .sub {
    display: none;
  }
  .config-main-header h1 {
    display: grid;
    justify-items: start;
    gap: 4px;
  }
  .config-main-header h1 .config-title-text {
    max-width: 100%;
  }
  .config-main-header h1 .badge {
    flex: 0 0 auto;
    width: fit-content;
    max-width: 100%;
    margin-left: 0;
  }
  /* MP 的共享 .csx-scope .topbar .actions 在手机档会整行换到下面；
     Config 的“返回总览”必须与标题组处在同一顶栏行，并从顶部对齐。 */
  .config-main-header {
    align-items: flex-start;
    flex-wrap: nowrap;
  }
  .config-main-header .actions {
    flex: 0 0 auto;
    margin-left: auto;
    justify-content: flex-end;
    flex-wrap: nowrap;
  }
  .config-sidebar {
    grid-area: sidebar;
    min-width: 0;
  }
  .segbar {
    grid-area: segbar;
  }
  .config-main-body {
    grid-area: stage;
    min-height: 0;
  }
  .config-main .dock {
    grid-area: dock;
  }
  /* 唯一滚动体：原型 .stage-scroll 已是 flex:1 + overflow-y:auto +
     min-height:0；只补移动端滚动质感（桌面端同款规则见原型正文）。 */
  .config-main-body > .stage-scroll {
    overscroll-behavior: contain;
    -webkit-overflow-scrolling: touch;
    overflow-x: hidden;
  }
}

/* 3.9.13：页模式（工作台 / 独立仪表盘同级页切换，:page-mode="true"）——
   根节点铺满挂载区，不再按弹窗尺寸。双类特异度（0,2,0）+ 后置位置，
   压过 ≤960px 块的移动端定高与 ≤768px 的 :global overlay 尺寸规则；
   那两条一行不动，齿轮链仍靠它们。 */
.cloud-subscribe-config.config-page-mode {
  width: 100%;
  max-width: 100%;
  height: 100%;
  max-height: 100%;
}

/* 页面模式规则位于 ≤960px 块之后，故在此明确让配置页根节点也铺满移动视口。 */
@media (max-width: 960px) {
  .cloud-subscribe-config.config-page-mode {
    height: 100dvh;
    min-height: 100dvh;
    max-height: 100dvh;
  }
}

</style>
